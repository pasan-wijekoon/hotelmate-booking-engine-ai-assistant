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
    RUN_TIMEOUT_SECONDS,
)
from backend.coordinator.catalog import get_default_agent_catalog, load_specialized_agents
from backend.coordinator.llm import OpenRouterChatClient, FakeChatClient
from backend.coordinator.rules import LOCKED_PLATFORM_RULES
from backend.coordinator.state_service import default_state_service
from backend.tools.default_agent_tools.common import SessionContext, ToolDefinition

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
        self.llm = llm_client or OpenRouterChatClient()
        self.state_service = state_service

    async def _build_tool_catalog(self) -> tuple[dict[str, ToolDefinition], list[dict[str, Any]]]:
        """Collects all tools from default + specialized agents formatted for LLM function calling."""
        default_agents = get_default_agent_catalog(self.ctx)
        specialized = await load_specialized_agents(self.ctx)

        tools_by_name: dict[str, ToolDefinition] = {}
        for agent in list(default_agents.values()) + specialized:
            for tool in agent.tools:
                tools_by_name[tool.name] = tool

        # Format for OpenAI / OpenRouter function calling
        llm_tools = []
        for name, tool in tools_by_name.items():
            llm_tools.append({
                "type": "function",
                "function": {
                    "name": name,
                    "description": tool.description,
                    "parameters": {
                        "type": "object",
                        "properties": {},  # Model derives kwargs from description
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

        history: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}] + list(messages)

        step_count = 0
        delegation_count = 0
        call_history: list[str] = []

        while step_count < MAX_COORDINATOR_STEPS:
            # Check elapsed wall time
            if time.time() - start_time > RUN_TIMEOUT_SECONDS:
                logger.warning("Coordinator run exceeded timeout limit.")
                return {
                    "reply": "I'm sorry, your request took a bit longer than expected to process. Please contact the front desk directly for immediate assistance.",
                    "steps": step_count,
                    "limit_reached": "timeout",
                }

            step_count += 1
            response = await self.llm.chat(history, tools=llm_tools if llm_tools else None)

            tool_calls = response.get("tool_calls")
            if not tool_calls:
                # Coordinator reached final answer
                return {
                    "reply": response.get("content") or "",
                    "steps": step_count,
                    "limit_reached": None,
                }

            # Append assistant message with tool calls to history
            history.append(response)

            for tc in tool_calls:
                fn = tc.get("function", {})
                call_name = fn.get("name")
                raw_args = fn.get("arguments") or "{}"

                # Guardrail: Check identical tool calls
                call_sig = f"{call_name}:{raw_args}"
                if call_history.count(call_sig) >= MAX_IDENTICAL_TOOL_CALLS:
                    return {
                        "reply": "I encountered repeated identical inquiries with the hotel system. Please let me know how else I can help or contact the hotel directly.",
                        "steps": step_count,
                        "limit_reached": "identical_calls",
                    }
                call_history.append(call_sig)

                delegation_count += 1
                if delegation_count > MAX_DELEGATIONS_PER_RUN:
                    return {
                        "reply": "I'm having trouble retrieving all options right now. Would you like me to connect you with our reservations desk?",
                        "steps": step_count,
                        "limit_reached": "max_delegations",
                    }

                # Status notification callback
                if on_status:
                    await asyncio.to_thread(on_status, f"checking_{call_name}")

                tool_def = tools_by_name.get(call_name)
                if not tool_def:
                    tool_result = {"success": False, "error": f"Tool '{call_name}' not in catalog."}
                else:
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                        tool_result = await tool_def.fn(**args)
                    except Exception as exc:
                        tool_result = {"success": False, "error": str(exc)}

                # Append tool response
                history.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", "call_1"),
                    "name": call_name,
                    "content": json.dumps(tool_result),
                })

        # Hit max steps limit
        return {
            "reply": "I was unable to complete all steps in time. Please contact hotel reservations directly.",
            "steps": step_count,
            "limit_reached": "max_steps",
        }
