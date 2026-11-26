"""
Tests for Availability Check Agent and Tools.
Verifies compliance with Availability_agent_Flow.svg:
1. Child policy check via IBE API (with Option A fallback: adding child as adult).
2. Room types with rateplans for stay dates.
3. Parallel rateplan and mealplan resolution.
4. Selection summary and booking handoff confirmation.
"""

from unittest.mock import AsyncMock
import pytest

from backend.agents.default import Availability_Check_agent
from backend.tools.default_agent_tools import availability_check_agent_tools
from backend.tools.default_agent_tools.common import SessionContext
from backend.service.pms_client import PmsTimeout


class FakePms:
    def __init__(self, policy=None, room_types=None, rates=None, meal_plans=None, allocations=None):
        self.policy = policy or {
            "childFriendly": True,
            "childAgeMin": 0,
            "childAgeMax": 12,
            "ibE_ChildPolicy": "Children aged 0-12 stay free.",
        }
        self.room_types = room_types or [
            {
                "hotelRoomTypeID": 7,
                "hotelID": 42,
                "roomType": "Deluxe Ocean View",
                "noOfRooms": 5,
                "adultSpace": 2,
                "childSpace": 1,
                "finAct": True,
            },
            {
                "hotelRoomTypeID": 8,
                "hotelID": 42,
                "roomType": "Single Standard",
                "adultSpace": 1,
                "childSpace": 0,
                "finAct": True,
                "noOfRooms": 2,
            },
        ]
        self.rates = rates or [
            {
                "hotelRatePlanID": 101,
                "roomTypeID": 7,
                "rateCode": "BAR",
                "defaultRate": 150.0,
            }
        ]
        self.meal_plans = meal_plans or [
            {
                "mealPlanID": 1,
                "mealPlan": "Bed & Breakfast",
                "breakFast": True,
                "lunch": False,
                "dinner": False,
                "ai": False,
            }
        ]
        self.allocations = allocations or [{"id": 1, "hotelId": 42, "breakfast": True}]

    async def get_ibe_policies(self, hotel_id: int):
        return self.policy

    async def get_hotel_room_types(self, hotel_id: int):
        return self.room_types

    async def get_room_type_availability(self, hotel_id: int):
        return [
            {"hotelID": hotel_id, "hotelRoomTypeID": 7, "dt": "2026-12-04T00:00:00", "noOfRooms": 5, "sold": 1},
            {"hotelID": hotel_id, "hotelRoomTypeID": 7, "dt": "2026-12-05T00:00:00", "noOfRooms": 5, "sold": 1},
        ]

    async def get_hotel_rateplans_availability(self, hotel_id: int, start_date: str, end_date: str, **kwargs):
        return self.rates

    async def get_meal_plans(self):
        return self.meal_plans

    async def get_hotel_meal_allocations(self, hotel_id: int):
        return self.allocations


@pytest.fixture
def session_ctx():
    return SessionContext(hotel_id=42, session_id="test-avail-session", pms=FakePms())


def test_availability_agent_descriptor():
    assert Availability_Check_agent.AVAILABILITY_CHECK_AGENT_NAME == "Availability Check"
    instructions = Availability_Check_agent.AVAILABILITY_CHECK_AGENT_INSTRUCTIONS
    assert "Availability_agent_Flow.svg" in instructions
    assert "check_child_policy" in instructions
    assert "Option A" in instructions
    assert "confirm_availability_summary" in instructions


@pytest.mark.asyncio
async def test_check_child_policy_valid(session_ctx):
    tools = availability_check_agent_tools.build_tools(session_ctx)
    child_tool = next(t for t in tools if t.name == "check_child_policy")

    # Children aged 5 is within 0-12
    result = await child_tool.fn(adults=2, children=1, child_ages=[5])
    assert result["success"] is True
    assert result["data"]["child_defined"] is True
    assert result["data"]["adults"] == 2
    assert result["data"]["children"] == 1


@pytest.mark.asyncio
async def test_check_child_policy_option_a_fallback():
    # Hotel does not allow children (not child friendly)
    pms = FakePms(policy={"childFriendly": False, "ibE_ChildPolicy": "Adults only resort."})
    ctx = SessionContext(hotel_id=42, session_id="test-option-a", pms=pms)
    tools = availability_check_agent_tools.build_tools(ctx)
    child_tool = next(t for t in tools if t.name == "check_child_policy")

    result = await child_tool.fn(adults=2, children=1)
    assert result["success"] is True
    assert result["data"]["child_defined"] is False
    assert result["data"]["option_a_adults"] == 3
    assert result["data"]["option_a_children"] == 0
    assert "Option A" in result["data"]["resolution_prompt"]


@pytest.mark.asyncio
async def test_get_available_room_types_with_rates(session_ctx):
    tools = availability_check_agent_tools.build_tools(session_ctx)
    tool = next(t for t in tools if t.name == "get_available_room_types_with_rates")

    result = await tool.fn(
        check_in="2026-12-04",
        check_out="2026-12-06",
        adults=2,
        children=1,
    )
    assert result["success"] is True
    room_types = result["data"]["room_types"]
    assert len(room_types) == 1
    assert room_types[0]["room_type_id"] == 7
    assert room_types[0]["has_rateplans"] is True


@pytest.mark.asyncio
async def test_get_parallel_rate_and_meal_plans(session_ctx):
    tools = availability_check_agent_tools.build_tools(session_ctx)
    tool = next(t for t in tools if t.name == "get_parallel_rate_and_meal_plans")

    result = await tool.fn(
        room_type_id=7,
        check_in="2026-12-04",
        check_out="2026-12-06",
        adults=2,
        children=1,
    )
    assert result["success"] is True
    assert len(result["data"]["rate_plans"]) > 0
    assert len(result["data"]["meal_plans"]) > 0
    assert result["data"]["rate_plans"][0]["rate_plan_id"] == 101
    assert result["data"]["meal_plans"][0]["meal_plan_id"] == 1


@pytest.mark.asyncio
async def test_confirm_availability_summary(session_ctx):
    tools = availability_check_agent_tools.build_tools(session_ctx)
    tool = next(t for t in tools if t.name == "confirm_availability_summary")

    result = await tool.fn(
        room_type_id=7,
        rate_plan_id=101,
        meal_plan_id=1,
        check_in="2026-12-04",
        check_out="2026-12-06",
        adults=2,
        children=1,
    )
    assert result["success"] is True
    assert result["data"]["availability_confirmed"] is True
    assert result["data"]["ready_for_booking"] is True
    assert "confirmation_token" in result["data"]


@pytest.mark.asyncio
async def test_missing_room_and_full_house_rows_mean_capacity_available():
    class EmptyInventoryPms(FakePms):
        async def get_json(self, path, params=None):
            return []

    pms = EmptyInventoryPms()
    result = await availability_check_agent_tools.check_room_availability(
        42, "2026-12-04", "2026-12-08", 7, pms=pms
    )
    assert result["success"] is True
    assert result["available"] is True


@pytest.mark.asyncio
async def test_partial_inventory_rows_mean_missing_nights_have_capacity():
    class PartialInventoryPms(FakePms):
        async def get_json(self, path, params=None):
            if "room-type-availability" in path:
                return [{"hotelID": 42, "hotelRoomTypeID": 7, "dt": "2026-12-04", "sold": 1}]
            return []

    result = await availability_check_agent_tools.check_room_availability(
        42, "2026-12-04", "2026-12-08", 7, pms=PartialInventoryPms()
    )
    assert result["success"] is True
    assert result["available"] is True


@pytest.mark.asyncio
async def test_room_sold_out_is_reported():
    class SoldOutPms(FakePms):
        async def get_json(self, path, params=None):
            if "room-type-availability" in path:
                return [{"hotelID": 42, "hotelRoomTypeID": 7, "dt": "2026-12-05", "noOfRooms": 5, "sold": 5}]
            return []

    result = await availability_check_agent_tools.check_room_availability(
        42, "2026-12-04", "2026-12-08", 7, pms=SoldOutPms()
    )
    assert result["success"] is True
    assert result["available"] is False
    assert result["reason"] == "room_type_unavailable"
    assert result["sold_out_date"] == "2026-12-05"


@pytest.mark.asyncio
async def test_full_house_sold_out_is_reported():
    class FullHousePms(FakePms):
        async def get_json(self, path, params=None):
            if "full-house-availability" in path:
                return [{"hotelID": 42, "dt": "2026-12-06", "available": 0}]
            return []

    result = await availability_check_agent_tools.check_room_availability(
        42, "2026-12-04", "2026-12-08", 7, pms=FullHousePms()
    )
    assert result["success"] is True
    assert result["available"] is False
    assert result["reason"] == "hotel_full"


@pytest.mark.asyncio
async def test_unknown_room_type_is_validation():
    result = await availability_check_agent_tools.check_room_availability(
        42, "2026-12-04", "2026-12-08", 999, pms=FakePms()
    )
    assert result["success"] is False
    assert result["kind"] == "validation"


@pytest.mark.asyncio
async def test_availability_timeout_is_retryable():
    class TimeoutPms(FakePms):
        async def get_json(self, path, params=None):
            if "room-type-availability" in path:
                raise PmsTimeout("timed out")
            return []

    tool = next(t for t in availability_check_agent_tools.build_tools(
        SessionContext(hotel_id=42, session_id="timeout", pms=TimeoutPms())
    ) if t.name == "check_availability")
    result = await tool.fn("2026-12-04", "2026-12-08", 7)
    assert result["success"] is False
    assert result["error"]["kind"] == "transient"
    assert result["error"]["retryable"] is True
