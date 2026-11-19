import pytest
from backend.tools.default_agent_tools.common import SessionContext
from backend.tools.default_agent_tools import (
    availability_check_agent_tools,
    ratePlan_Selection_agent_tools,
    mealplan_selection_agent_tools,
    upselling_agent_tools,
    booking_agent_tools,
    payment_agent_tools,
)


def test_all_tools_conform_to_description_specification():
    ctx = SessionContext(hotel_id=1, session_id="test-session")
    tool_modules = [
        availability_check_agent_tools,
        ratePlan_Selection_agent_tools,
        mealplan_selection_agent_tools,
        upselling_agent_tools,
        booking_agent_tools,
        payment_agent_tools,
    ]

    all_tools = []
    for mod in tool_modules:
        assert hasattr(mod, "build_tools"), f"Module {mod.__name__} must define build_tools(ctx)"
        tools = mod.build_tools(ctx)
        assert len(tools) > 0, f"Module {mod.__name__} returned empty tools"
        all_tools.extend(tools)

    for tool in all_tools:
        desc = tool.description
        assert "Inputs:" in desc, f"Tool {tool.name} missing 'Inputs:' section"
        assert "Output:" in desc, f"Tool {tool.name} missing 'Output:' section"


def test_tools_hide_hotel_id_from_model():
    import inspect
    ctx = SessionContext(hotel_id=1, session_id="test-session")
    tool_modules = [
        availability_check_agent_tools,
        ratePlan_Selection_agent_tools,
        mealplan_selection_agent_tools,
        upselling_agent_tools,
        booking_agent_tools,
        payment_agent_tools,
    ]

    for mod in tool_modules:
        tools = mod.build_tools(ctx)
        for t in tools:
            sig = inspect.signature(t.fn)
            assert "hotel_id" not in sig.parameters, (
                f"Tool {t.name} exposes 'hotel_id' in its signature! Tools must bind it from SessionContext."
            )
