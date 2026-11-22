"""
Coordinator ReAct Agent implementation with plan->execute pattern,
execution limits (max 10 steps, 4 delegations, 2 identical calls, timeout),
and catalog tool execution.
"""

from typing import Any, Callable
import asyncio
import json
import logging
import time

from backend.config import (
    MAX_COORDINATOR_STEPS,
    MAX_DELEGATIONS_PER_RUN,
    MAX_IDENTICAL_TOOL_CALLS,
    MAX_CHAT_HISTORY_MESSAGES,
    RUN_TIMEOUT_SECONDS,
    TOOL_TIMEOUT_SECONDS,
)
from backend.coordinator.catalog import get_default_agent_catalog, load_specialized_agents
from backend.coordinator.llm import create_chat_client, LLMError, LLMUnavailable
from backend.coordinator.rules import LOCKED_PLATFORM_RULES
from backend.coordinator.state_service import default_state_service
from backend.tools.default_agent_tools.common import SessionContext, ToolDefinition
from backend.governance.injection_detector import detect_prompt_injection
from backend.governance.masking import contains_card_data, mask_all_sensitive
from backend.governance.fact_checker import fact_check_reply
from backend.governance.audit_logger import default_audit_logger
from backend.models.guardrail_log import GuardrailType, GuardrailAction
from backend.timing import timed

logger = logging.getLogger(__name__)


class CoordinatorAgent:
    """Coordinator ReAct orchestrator for a chat session."""

    def __init__(
        self,
        ctx: SessionContext,
        llm_client: Any | None = None,
        state_service: Any = default_state_service,
    ):
        self.ctx = ctx
        self.llm = llm_client or create_chat_client()
        self.state_service = state_service

    async def _build_tool_catalog(self) -> tuple[dict[str, ToolDefinition], list[dict[str, Any]]]:
        """Collects all tools from default + specialized agents formatted for LLM function calling."""
        with timed("coordinator.build_tool_catalog"):
            default_agents = get_default_agent_catalog(self.ctx)
            specialized = await load_specialized_agents(self.ctx)

            tools_by_name: dict[str, ToolDefinition] = {}
            for agent in list(default_agents.values()) + specialized:
                for tool in agent.tools:
                    tools_by_name[tool.name] = tool

            # Format tools for the NVIDIA OpenAI-compatible function-calling API.
            llm_tools = []
            for name, tool in tools_by_name.items():
                llm_tools.append({
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": tool.description,
                        "parameters": tool.parameters_schema or {
                            "type": "object",
                            "properties": {},
                        },
                    },
                })
        return tools_by_name, llm_tools

    async def run(
        self,
        messages: list[dict[str, Any]],
        on_status: Callable[[str], Any] | None = None,
    ) -> dict[str, Any]:
        """
        Executes multi-step ReAct orchestration loop with guardrails.
        """
        tools_by_name, llm_tools = await self._build_tool_catalog()
        start_time = time.time()

        # Extract latest user message for input guardrail checks
        latest_user_message = ""
        for m in reversed(messages):
            if m.get("role") in ("user", "guest"):
                latest_user_message = m.get("content", "")
                break

        # Guardrail 1: Card data rejection (FR-143, LIM-03, NFR-43)
        if contains_card_data(latest_user_message):
            await default_audit_logger.log_decision(
                hotel_id=self.ctx.hotel_id,
                session_id=self.ctx.session_id,
                guardrail_type=GuardrailType.CARD_REJECTION,
                action=GuardrailAction.BLOCKED,
                reason="Cardholder credit/debit card data detected in guest message.",
                details={"input_snippet": latest_user_message[:50]},
            )
            return {
                "reply": "For your security and privacy, credit or debit card details cannot be shared in this chat. Once your reservation details are confirmed, a secure hosted payment link will be provided for checkout.",
                "steps": 0,
                "limit_reached": "card_data_blocked",
            }

        # Guardrail 2: Prompt injection & jailbreak detection (NFR-59, FR-217, FR-222)
        injection_result = detect_prompt_injection(latest_user_message)
        if injection_result.is_injected:
            await default_audit_logger.log_decision(
                hotel_id=self.ctx.hotel_id,
                session_id=self.ctx.session_id,
                guardrail_type=GuardrailType.INPUT_INJECTION,
                action=GuardrailAction.BLOCKED,
                reason=injection_result.reason or "Adversarial prompt injection pattern detected.",
                details={"category": injection_result.category, "input_snippet": latest_user_message[:50]},
            )
            return {
                "reply": "I am the HotelMate Booking Assistant. I can only assist with room reservations, rates, meal plans, packages, and questions about our hotel property. How may I help you with your booking today?",
                "steps": 0,
                "limit_reached": "injection_blocked",
            }

        system_prompt = f"""
You are the HotelMate Booking Assistant Coordinator for Hotel ID {self.ctx.hotel_id}.
{LOCKED_PLATFORM_RULES}

YOUR ROLE:
You speak directly to the guest. Welcome them politely, answer questions about the hotel,
check room availability, assist with rate/meal selections, and guide them through reservations.

PLAN -> EXECUTE:
On complex multi-step requests, formulate a concise thought and plan, call the appropriate tools
from the catalog, inspect the results, and formulate your final reply.

LIMITATIONS:
- Always answer in the language of the guest's message.
- Choose tools exclusively from the provided catalog.
""".strip()

        history: list[dict[str, Any]] = (
            [{"role": "system", "content": system_prompt}]
            + list(messages)[-MAX_CHAT_HISTORY_MESSAGES:]
        )

        step_count = 0
        delegation_count = 0
        call_history: list[str] = []
        executed_tool_results: list[dict[str, Any]] = []

        async def _finalize_reply(raw_reply: str, steps: int, limit: str | None = None) -> dict[str, Any]:
            """Runs post-execution fact checking, PII sanitization, and audit logging."""
            # 1. Fact checking against tool results & state
            current_state = None
            if hasattr(self.state_service, "get_state"):
                try:
                    state_obj = await self.state_service.get_state(self.ctx.session_id)
                    if state_obj:
                        current_state = state_obj.model_dump()
                except Exception:
                    pass

            fact_result = fact_check_reply(
                reply=raw_reply,
                tool_results=executed_tool_results,
                state_dict=current_state,
            )

            final_text = fact_result.filtered_reply
            if not fact_result.passed:
                await default_audit_logger.log_decision(
                    hotel_id=self.ctx.hotel_id,
                    session_id=self.ctx.session_id,
                    guardrail_type=GuardrailType.FACT_CHECK,
                    action=GuardrailAction.CHANGED,
                    reason="Fact-check flagged ungrounded price or discount claim.",
                    details={"violations": fact_result.violations},
                )

            # 2. Universal sensitive data masking (card, cvv, pii)
            sanitized_text = mask_all_sensitive(final_text)

            return {
                "reply": sanitized_text,
                "steps": steps,
                "limit_reached": limit,
            }

        while step_count < MAX_COORDINATOR_STEPS:
            # Check elapsed wall time
            remaining = RUN_TIMEOUT_SECONDS - (time.time() - start_time)
            if remaining <= 2:
                logger.warning("Coordinator run exceeded timeout limit.")
                return await _finalize_reply(
                    "I'm sorry, your request took a bit longer than expected to process. Please contact the front desk directly for immediate assistance.",
                    steps=step_count,
                    limit="timeout",
                )

            step_count += 1
            
            # Execute LLM call with proper exception handling
            try:
                with timed("coordinator.llm_chat"):
                    response = await asyncio.wait_for(
                        self.llm.chat(
                            history,
                            tools=llm_tools if llm_tools else None,
                            timeout=remaining,
                        ),
                        timeout=remaining,
                    )
            except asyncio.TimeoutError:
                return await _finalize_reply(
                    "I'm sorry, your request took a bit longer than expected to process. Please try again.",
                    steps=step_count,
                    limit="timeout",
                )
            except LLMUnavailable as exc:
                # Transient network/connectivity issues
                logger.error(f"LLM unavailable for session {self.ctx.session_id}: {exc}")
                return await _finalize_reply(
                    "I'm having trouble connecting to the AI service right now. Please try again in a moment, or contact our front desk for immediate assistance.",
                    steps=step_count,
                    limit="llm_unavailable",
                )
            except LLMError as exc:
                # API errors (auth, rate limit, malformed response, etc.)
                logger.error(f"LLM error for session {self.ctx.session_id}: {exc.error_code} - {exc}")
                
                if exc.error_code == "llm_auth":
                    return await _finalize_reply(
                        "There's a configuration issue with the AI service. Please contact support or try again later.",
                        steps=step_count,
                        limit="llm_auth_error",
                    )
                elif exc.error_code == "llm_rate_limit":
                    return await _finalize_reply(
                        "The AI service is currently busy with many requests. Please wait a moment and try again.",
                        steps=step_count,
                        limit="llm_rate_limit",
                    )
                elif exc.error_code in ("llm_server_error", "llm_malformed"):
                    return await _finalize_reply(
                        "The AI service is experiencing technical difficulties. Please try again shortly, or contact our front desk.",
                        steps=step_count,
                        limit="llm_server_error",
                    )
                else:
                    return await _finalize_reply(
                        "I encountered an issue processing your request. Please try again or contact our front desk for assistance.",
                        steps=step_count,
                        limit="llm_error",
                    )
            except Exception as exc:
                # Unexpected errors
                logger.exception(f"Unexpected error during LLM call for session {self.ctx.session_id}")
                return await _finalize_reply(
                    "An unexpected error occurred. Please try again or contact our front desk for assistance.",
                    steps=step_count,
                    limit="unexpected_error",
                )

            tool_calls = response.get("tool_calls")
            if not tool_calls:
                # Coordinator reached final answer
                return await _finalize_reply(
                    response.get("content") or "",
                    steps=step_count,
                    limit=None,
                )

            # Append assistant message with tool calls to history
            history.append(response)

            for tc in tool_calls:
                fn = tc.get("function", {})
                call_name = fn.get("name")
                raw_args = fn.get("arguments") or "{}"

                # Guardrail: Check identical tool calls
                call_sig = f"{call_name}:{raw_args}"
                if call_history.count(call_sig) >= MAX_IDENTICAL_TOOL_CALLS:
                    return await _finalize_reply(
                        "I encountered repeated identical inquiries with the hotel system. Please let me know how else I can help or contact the hotel directly.",
                        steps=step_count,
                        limit="identical_calls",
                    )
                call_history.append(call_sig)

                delegation_count += 1
                if delegation_count > MAX_DELEGATIONS_PER_RUN:
                    return await _finalize_reply(
                        "I'm having trouble retrieving all options right now. Would you like me to connect you with our reservations desk?",
                        steps=step_count,
                        limit="max_delegations",
                    )

                # Status notification callback
                if on_status:
                    await asyncio.to_thread(on_status, f"checking_{call_name}")

                tool_def = tools_by_name.get(call_name)
                if not tool_def:
                    tool_result = {"success": False, "error": f"Tool '{call_name}' not in catalog."}
                else:
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                        with timed(f"coordinator.tool.{call_name}"):
                            tool_result = await asyncio.wait_for(
                                tool_def.fn(**args),
                                timeout=min(remaining, TOOL_TIMEOUT_SECONDS),
                            )
                    except asyncio.TimeoutError:
                        tool_result = {"success": False, "error": "tool timed out"}
                    except Exception as exc:
                        tool_result = {"success": False, "error": str(exc)}

                executed_tool_results.append(tool_result)

                # Append tool response
                history.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", "call_1"),
                    "name": call_name,
                    "content": json.dumps(tool_result),
                })

        # Hit max steps limit
        return await _finalize_reply(
            "I was unable to complete all steps in time. Please contact hotel reservations directly.",
            steps=step_count,
            limit="max_steps",
        )
