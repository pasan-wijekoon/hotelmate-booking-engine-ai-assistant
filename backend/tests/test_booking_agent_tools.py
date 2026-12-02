"""
Tests for Booking Agent and Tools.
Verifies compliance with updated Booking_agent.svg:
1. Receive confirmed handoff from Availability Agent.
2. Selection complete? Fallback handoff to Availability if incomplete.
3. Record selection keeping room numbers internal.
4. Record remarks (accept guest decline).
5. Verify booking completion before returning to Coordinator.
"""

import pytest
from backend.agents.default import booking_agent
from backend.tools.default_agent_tools import booking_agent_tools
from backend.tools.default_agent_tools.common import SessionContext
from backend.tools.default_agent_tools.availability_check_agent_tools import check_room_availability
from backend.tools.default_agent_tools.ratePlan_Selection_agent_tools import calculate_hotel_rate
from backend.tools.default_agent_tools.booking_agent_tools import recheck_booking


class FakeBookingPms:
    async def get_available_rooms(self, hotel_id, room_type_id, check_in, check_out):
        return [
            {"roomTypeID": room_type_id, "roomType": "Deluxe", "roomId": 1001, "roomNo": "101"},
            {"roomTypeID": room_type_id, "roomType": "Deluxe", "roomId": 1002, "roomNo": "102"},
        ]


@pytest.fixture
def session_ctx():
    return SessionContext(hotel_id=42, session_id="test-booking-session", pms=FakeBookingPms())


def test_booking_agent_descriptor():
    assert booking_agent.BOOKING_AGENT_NAME == "Booking"
    instructions = booking_agent.BOOKING_AGENT_INSTRUCTIONS
    assert "Booking_Agent_Flow.svg" in instructions
    assert "validate_booking_handoff" in instructions
    assert "record_booking_selection" in instructions
    assert "record_booking_remarks" in instructions
    assert "verify_booking_complete" in instructions


@pytest.mark.asyncio
async def test_validate_booking_handoff_complete(session_ctx):
    tools = booking_agent_tools.build_tools(session_ctx)
    validate_tool = next(t for t in tools if t.name == "validate_booking_handoff")

    result = await validate_tool.fn(
        check_in="2026-12-04",
        check_out="2026-12-06",
        room_type_id=7,
        rate_plan_id=101,
        meal_plan_id=1,
        adults=2,
        children=0,
    )
    assert result["success"] is True
    assert result["data"]["selection_complete"] is True
    assert result["data"]["room_type_id"] == 7


@pytest.mark.asyncio
async def test_validate_booking_handoff_incomplete_triggers_fallback(session_ctx):
    tools = booking_agent_tools.build_tools(session_ctx)
    validate_tool = next(t for t in tools if t.name == "validate_booking_handoff")

    # Missing check_out and rate_plan_id
    result = await validate_tool.fn(
        check_in="2026-12-04",
        room_type_id=7,
        adults=2,
    )
    assert result["success"] is True
    assert result["data"]["selection_complete"] is False
    assert result["data"]["action"] == "handoff_to_availability"
    assert "check_out" in result["data"]["missing_details"]
    assert "rate_plan_id" in result["data"]["missing_details"]


@pytest.mark.asyncio
async def test_record_booking_selection_keeps_room_number_internal(session_ctx):
    tools = booking_agent_tools.build_tools(session_ctx)
    record_tool = next(t for t in tools if t.name == "record_booking_selection")

    result = await record_tool.fn(
        room_type_id=7,
        rate_plan_id=101,
        meal_plan_id=1,
    )
    assert result["success"] is True
    assert result["data"]["selection_recorded"] is True
    assert result["data"]["room_assignment_internal"] is True
    # Crucial: Ensure physical room number (e.g. "101") is NOT exposed in the output
    assert "roomNo" not in result["data"]
    assert "room_no" not in result["data"]


@pytest.mark.asyncio
async def test_record_booking_remarks_and_decline(session_ctx):
    tools = booking_agent_tools.build_tools(session_ctx)
    remarks_tool = next(t for t in tools if t.name == "record_booking_remarks")

    # With remarks
    res_remarks = await remarks_tool.fn(remarks="Quiet high floor room please")
    assert res_remarks["success"] is True
    assert res_remarks["data"]["remarks_recorded"] is True
    assert res_remarks["data"]["special_requests"] == "Quiet high floor room please"
    assert res_remarks["data"]["declined"] is False

    # Guest declines
    res_decline = await remarks_tool.fn(remarks=None)
    assert res_decline["success"] is True
    assert res_decline["data"]["declined"] is True


@pytest.mark.asyncio
async def test_verify_booking_complete_and_return_to_coordinator(session_ctx):
    tools = booking_agent_tools.build_tools(session_ctx)
    verify_tool = next(t for t in tools if t.name == "verify_booking_complete")

    # Missing email
    incomplete = await verify_tool.fn(guest_name="John Doe", guest_phone="+94711234567")
    assert incomplete["data"]["details_complete"] is False
    assert "guest_email" in incomplete["data"]["missing_fields"]

    # Complete
    complete = await verify_tool.fn(
        guest_name="John Doe",
        guest_email="john@example.com",
        guest_phone="+94711234567",
    )
    assert complete["success"] is True
    assert complete["data"]["details_complete"] is True
    assert complete["data"]["action"] == "back_to_coordinator"


@pytest.mark.asyncio
async def test_recheck_passes_quote_currency_and_transcript_stay():
    class RecheckPms:
        def __init__(self):
            self.captured = {}

        async def get_hotel_room_types(self, hotel_id):
            return [{
                "hotelRoomTypeID": 6,
                "roomType": "Deluxe Room",
                "finAct": False,
            }]

        async def get_available_rooms(self, hotel_id, room_type_id, check_in, check_out):
            self.captured["availability"] = (hotel_id, room_type_id, check_in, check_out)
            return [{"roomTypeID": 6, "roomId": 9}]

        async def get_json(self, path, params=None):
            self.captured["rate"] = (path, dict(params or {}))
            return {
                "ratePlanId": 398,
                "roomTypeId": 6,
                "mealPlanId": 1,
                "currencyCode": "LKR",
                "totalRate": 4200.0,
                "averageRate": 700.0,
                "dailyRates": [{"date": "2026-12-06", "rate": 700.0}],
                "totalDays": 6,
            }

    pms = RecheckPms()
    result = await recheck_booking(
        1,
        6,
        398,
        "2026-12-06",
        "2026-12-12",
        2,
        1,
        meal_plan_id=1,
        expected_total="4200.00",
        currency_code="LKR",
        pms=pms,
    )

    assert result["success"] is True
    assert result["available"] is True
    assert result["rate_changed"] is False
    assert pms.captured["availability"] == (
        1, 6, "2026-12-06", "2026-12-12",
    )
    assert pms.captured["rate"][0] == "/api/hotelrateplans/calculate-rate"
    assert pms.captured["rate"][1]["currencyCode"] == "LKR"
    assert pms.captured["rate"][1]["paxCount"] == 3
    assert pms.captured["rate"][1]["mealPlanId"] == 1
