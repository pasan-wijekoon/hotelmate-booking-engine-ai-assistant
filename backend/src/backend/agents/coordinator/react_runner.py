"""Reusable bounded ReAct loop for coordinators and worker agents."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from backend.agents.default.coordinator.observation import Observation, classify
from backend.agents.default.coordinator.trace import ReActTrace
from backend.tools.default_agent_tools.common import ToolDefinition
from backend.observability.langfuse import start_span, update_span


@dataclass
class RunnerConfig:
    max_steps: int
    max_identical_calls: int
    timeout_seconds: float
    tool_timeout_seconds: float
    allow_parallel: bool = True
    model: str | None = None


@dataclass
class RunnerResult:
    final_content: str = ""
    stop_reason: str = "final"
    steps: int = 0
    observations: list[Observation] = field(default_factory=list)

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)


class ReActRunner:
    def __init__(
        self,
        llm: Any,
        tools: dict[str, ToolDefinition],
        config: RunnerConfig,
        trace: ReActTrace,
        classify=classify,
    ):
        self.llm = llm
        self.tools = tools
        self.config = config
        self.trace = trace
        self.classify = classify

    @staticmethod
    def _canonical(name: str, arguments: dict[str, Any]) -> str:
        payload = json.dumps(arguments, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return f"{name}:{hashlib.sha256(payload.encode('utf-8')).hexdigest()}"

    async def run(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        state_provider: Callable[[], Awaitable[str]],
        on_observation: Callable[[Observation], Awaitable[None]] | None = None,
    ) -> RunnerResult:
        start = time.monotonic()
        history = [{"role": "system", "content": system_prompt}] + list(messages)
        call_counts: dict[str, int] = {}
        observations: list[Observation] = []
        llm_tools = [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": tool.description,
                    "parameters": tool.parameters_schema or {"type": "object", "properties": {}},
                },
            }
            for name, tool in self.tools.items()
        ]

        async def invoke(prepared: dict[str, Any]) -> tuple[dict[str, Any], Observation]:
            name = prepared["name"]
            arguments = prepared["arguments"]
            if prepared.get("invalid") or name not in self.tools:
                return prepared, Observation(
                    tool=name or "unknown",
                    ok=False,
                    kind="validation",
                    retryable=False,
                    message="The requested operation or arguments are invalid.",
                )
            tool = self.tools[name]
            attempts = 0
            while attempts < 2:
                attempts += 1
                remaining = self.config.timeout_seconds - (time.monotonic() - start)
                if remaining <= 0:
                    return prepared, Observation(
                        tool=name, ok=False, kind="transient", retryable=False,
                        message="The operation timed out.",
                    )
                try:
                    with start_span(
                        f"tool.{name}",
                        input=arguments,
                        metadata={"attempt": attempts},
                    ) as span:
                        result = await asyncio.wait_for(
                            tool.fn(**arguments),
                            timeout=min(remaining, self.config.tool_timeout_seconds),
                        )
                        update_span(span, output=result)
                    observation = Observation.from_result(name, result)
                    if observation.kind == "transient" and observation.retryable and attempts < 2:
                        continue
                    return prepared, observation
                except asyncio.TimeoutError:
                    observation = Observation(
                        tool=name, ok=False, kind="transient", retryable=True,
                        message="The operation timed out.",
                    )
                except Exception as exc:
                    kind, retryable, hint = self.classify(exc)
                    observation = Observation(
                        tool=name, ok=False, kind=kind, retryable=retryable,
                        message=str(exc), hint=hint,
                    )
                if observation.kind != "transient" or not observation.retryable or attempts == 2:
                    return prepared, observation
            return prepared, observation

        for step_number in range(1, self.config.max_steps + 1):
            remaining = self.config.timeout_seconds - (time.monotonic() - start)
            if remaining <= 0:
                return RunnerResult("", "timeout", step_number - 1, observations)
            state_text = await state_provider()
            history[0] = {"role": "system", "content": f"{system_prompt}\n<STATE>\n{state_text}\n</STATE>"}
            try:
                response = await asyncio.wait_for(
                    self.llm.chat(history, tools=llm_tools or None, timeout=remaining),
                    timeout=remaining,
                )
            except asyncio.TimeoutError:
                return RunnerResult("", "timeout", step_number - 1, observations)
            except Exception:
                return RunnerResult("", "llm_error", step_number - 1, observations)
            tool_calls = response.get("tool_calls") or []
            if not tool_calls:
                return RunnerResult(
                    str(response.get("content") or "").strip(),
                    "final",
                    step_number,
                    observations,
                )

            thought = str(response.get("content") or "")
            history.append({"role": "assistant", "content": thought, "tool_calls": tool_calls})
            step_start = time.monotonic()
            prepared_calls: list[dict[str, Any]] = []
            for call in tool_calls:
                function = call.get("function", {})
                name = str(function.get("name") or "")
                raw_arguments = function.get("arguments") or "{}"
                try:
                    arguments = json.loads(raw_arguments) if isinstance(raw_arguments, str) else raw_arguments
                    if not isinstance(arguments, dict):
                        raise ValueError
                except (TypeError, ValueError, json.JSONDecodeError):
                    prepared_calls.append({
                        "call": call, "name": name,
                        "arguments": {}, "invalid": True,
                    })
                    continue
                if name not in self.tools:
                    prepared_calls.append({
                        "call": call, "name": name,
                        "arguments": arguments, "invalid": True,
                    })
                    continue
                key = self._canonical(name, arguments)
                count = call_counts.get(key, 0)
                if count >= self.config.max_identical_calls:
                    return RunnerResult(
                        "", "identical_calls", step_number, observations,
                    )
                call_counts[key] = count + 1
                prepared_calls.append({
                    "call": call, "name": name,
                    "arguments": arguments, "invalid": False,
                })

            if self.config.allow_parallel and len(prepared_calls) > 1:
                invoked = await asyncio.gather(*(invoke(item) for item in prepared_calls))
            else:
                invoked = []
                for item in prepared_calls:
                    invoked.append(await invoke(item))

            step_observations: list[Observation] = []
            actions: list[dict[str, str]] = []
            for item, observation in invoked:
                step_observations.append(observation)
                observations.append(observation)
                actions.append({"tool": item["name"], "args_sig": self._canonical(item["name"], item["arguments"])})
                if on_observation is not None:
                    await on_observation(observation)
                history.append({
                    "role": "tool",
                    "tool_call_id": item["call"].get("id", "call"),
                    "name": item["name"],
                    "content": observation.to_model_json(),
                })
            self.trace.add(
                index=step_number,
                thought=thought,
                actions=actions,
                observations=step_observations,
                elapsed_ms=int((time.monotonic() - step_start) * 1000),
            )
            if any(item.kind == "auth" for _, item in invoked):
                return RunnerResult("", "non_retryable_error", step_number, observations)
            if any(item.kind == "unknown" and not item.retryable for _, item in invoked):
                return RunnerResult("", "non_retryable_error", step_number, observations)
            if any(item.kind == "business_rule" and not item.retryable for _, item in invoked):
                return RunnerResult("", "non_retryable_error", step_number, observations)

        return RunnerResult("", "max_steps", self.config.max_steps, observations)
