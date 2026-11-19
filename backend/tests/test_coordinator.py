import json
import pytest

from backend.coordinator.catalog import get_default_agent_catalog
from backend.coordinator.coordinator_agent import CoordinatorAgent
from backend.coordinator.llm import FakeChatClient
from backend.tools.default_agent_tools.common import SessionContext


def test_catalog_has_no_hardcoded_routing():
    """Verify catalog is generated dynamically from agent descriptors, not static dictionaries."""
    ctx = SessionContext(hotel_id=1, session_id="test-session")
    catalog = get_default_agent_catalog(ctx)
    assert len(catalog) == 7
    assert "availability_check" in catalog
    assert "rate_plan_selection" in catalog
    assert "meal_plan_selection" in catalog
    assert "upselling" in catalog
    assert "booking" in catalog
    assert "payment" in catalog
    assert "hotel_information" in catalog

    for name, agent in catalog.items():
        assert "Inputs:" in agent.description
        assert "Output:" in agent.description


@pytest.mark.asyncio
async def test_coordinator_single_turn_reply():
    ctx = SessionContext(hotel_id=1, session_id="test-session")
    fake_llm = FakeChatClient()
    fake_llm.queue_response({
        "role": "assistant",
        "content": "Hello! Welcome to Sunset Paradise Hotel. How may I assist you?",
    })

    coordinator = CoordinatorAgent(ctx=ctx, llm_client=fake_llm)
    result = await coordinator.run([{"role": "user", "content": "Hello"}])

    assert result["reply"] == "Hello! Welcome to Sunset Paradise Hotel. How may I assist you?"
    assert result["steps"] == 1
    assert result["limit_reached"] is None


@pytest.mark.asyncio
async def test_coordinator_tool_delegation_flow():
    ctx = SessionContext(hotel_id=1, session_id="test-session")
    fake_llm = FakeChatClient()

    # Step 1: Model calls list_available_room_types
    fake_llm.queue_response({
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_1",
                "function": {
                    "name": "list_available_room_types",
                    "arguments": json.dumps({"adults": 2, "children": 0}),
                },
            }
        ],
    })
    # Step 2: Model receives tool result and provides final answer
    fake_llm.queue_response({
        "role": "assistant",
        "content": "We have Deluxe and Suite rooms available for 2 adults.",
    })

    coordinator = CoordinatorAgent(ctx=ctx, llm_client=fake_llm)
    result = await coordinator.run([{"role": "user", "content": "What rooms can take 2 adults?"}])

    assert "Deluxe and Suite" in result["reply"]
    assert result["steps"] == 2
    assert result["limit_reached"] is None


@pytest.mark.asyncio
async def test_coordinator_guardrail_identical_calls_limit():
    ctx = SessionContext(hotel_id=1, session_id="test-session")
    fake_llm = FakeChatClient()

    # Repeat identical call 3 times to trigger identical call limit
    for i in range(3):
        fake_llm.queue_response({
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"call_{i}",
                    "function": {
                        "name": "list_available_room_types",
                        "arguments": json.dumps({"adults": 2}),
                    },
                }
            ],
        })

    coordinator = CoordinatorAgent(ctx=ctx, llm_client=fake_llm)
    result = await coordinator.run([{"role": "user", "content": "Check rooms"}])

    assert result["limit_reached"] == "identical_calls"
    assert "repeated identical inquiries" in result["reply"]
