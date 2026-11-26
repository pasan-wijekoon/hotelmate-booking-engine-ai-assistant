import pytest

from backend.agents.default.coordinator.agent_runtime import (
    AgentResult,
    HandoffRequest,
    _confirmed_availability,
    _confirmed_meal_plan,
    _confirmed_rate_plan,
)
from backend.agents.default.coordinator.observation import Observation
from backend.agents.default.coordinator.react_runner import ReActRunner, RunnerConfig
from backend.agents.default.coordinator.trace import ReActTrace
from backend.service.state_service import FieldOwnershipError, StateService
from backend.tools.default_agent_tools.common import ToolDefinition


@pytest.mark.asyncio
async def test_react_runner_timeout_returns_typed_stop_reason():
    async def slow_tool():
        import asyncio
        await asyncio.sleep(1)

    trace = ReActTrace(session_id="phase2")
    runner = ReActRunner(
        llm=object(),
        tools={"slow": ToolDefinition(
            name="slow",
            description="Slow test tool. Inputs: none. Output: delayed result.",
            fn=slow_tool,
        )},
        config=RunnerConfig(
            max_steps=1,
            max_identical_calls=1,
            timeout_seconds=0.01,
            tool_timeout_seconds=0.01,
        ),
        trace=trace,
    )
    async def provider():
        return "{}"

    class TimeoutLLM:
        async def chat(self, *args, **kwargs):
            import asyncio
            await asyncio.sleep(0.02)
            raise asyncio.TimeoutError

    runner.llm = TimeoutLLM()
    result = await runner.run("test", [], provider)
    assert result.stop_reason == "timeout"


def test_agent_result_and_handoff_contract():
    handoff = HandoffRequest(to_agent="meal_plan_selection", reason="Meal selection", carry={"meal_plan_id": 3})
    result = AgentResult(
        agent="rate_plan_selection",
        status="handoff",
        handoff=handoff,
        summary="Need meal-plan assistance.",
    )
    assert result.model_dump()["handoff"]["to_agent"] == "meal_plan_selection"


def test_availability_gate_requires_a_tool_confirmed_available_result():
    available = {
        "success": True,
        "available": True,
        "stay": {"check_in": "2026-12-04", "check_out": "2026-12-06"},
        "room_type_id": 7,
        "adults": 2,
        "children": 0,
    }
    confirmed = Observation(
        tool="check_availability",
        ok=True,
        data=available,
    )
    sold_out = Observation(
        tool="check_availability",
        ok=True,
        data={**available, "available": False},
    )

    assert _confirmed_availability([confirmed]) == {
        "check_in": "2026-12-04",
        "check_out": "2026-12-06",
        "room_type_id": 7,
        "adults": 2,
        "children": 0,
    }
    assert _confirmed_availability([confirmed, sold_out]) is None


def test_rate_and_meal_gates_require_structured_live_tool_results():
    rate = Observation(
        tool="check_rate_plan_availability",
        ok=True,
        data={
            "success": True,
            "available": True,
            "stay": {"check_in": "2026-12-04", "check_out": "2026-12-06"},
            "room_type_id": 7,
            "adults": 2,
            "children": 1,
            "rate_plan_ids": [4],
        },
    )
    meal = Observation(
        tool="offer_meal_plans",
        ok=True,
        data={
            "success": True,
            "count": 1,
            "meal_plans": [{"meal_plan_id": 3}],
            "rate_plan_ids": [4],
        },
    )
    empty_meal = Observation(
        tool="offer_meal_plans",
        ok=True,
        data={
            "success": True,
            "count": 0,
            "meal_plans": [],
            "rate_plan_ids": [4],
        },
    )

    assert _confirmed_rate_plan([rate]) == {
        "check_in": "2026-12-04",
        "check_out": "2026-12-06",
        "room_type_id": 7,
        "adults": 2,
        "children": 1,
        "rate_plan_ids": [4],
    }
    assert _confirmed_rate_plan([Observation(
        tool="check_rate_plan_availability",
        ok=True,
        data={**rate.data, "available": False},
    )]) is None
    assert _confirmed_meal_plan([meal]) == {
        "meal_plan_ids": [3],
        "rate_plan_ids": [4],
    }
    assert _confirmed_meal_plan([empty_meal]) is None


@pytest.mark.asyncio
async def test_state_ownership_rejects_wrong_writer():
    service = StateService(db_client={"agent_states": object()})
    with pytest.raises(FieldOwnershipError):
        await service.update_shared_state(
            hotel_id=1,
            session_id="phase2",
            expected_version=1,
            updates={"rate_plan_id": 42},
            writer_name="availability_check",
        )
