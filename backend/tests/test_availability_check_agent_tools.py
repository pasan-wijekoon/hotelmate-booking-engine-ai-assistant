"""
Tests for Availability Check Agent and Tools.
Verifies compliance with Availability_Check_Agent_Flow.svg:
1. Child policy retrieval from approved hotel documents without changing occupancy.
2. Room types with rateplans for stay dates.
3. Parallel rateplan and mealplan resolution.
4. Selection summary and booking handoff confirmation.
"""

from unittest.mock import AsyncMock
import asyncio
from datetime import datetime, timedelta
import pytest

from backend.agents.default import Availability_Check_agent
from backend.tools.default_agent_tools import availability_check_agent_tools
from backend.tools.default_agent_tools import mealplan_selection_agent_tools
from backend.tools.default_agent_tools import ratePlan_Selection_agent_tools
from backend.tools.default_agent_tools.common import SessionContext
from backend.tools.default_agent_tools.common import classify_residency, rate_plan_matches_residency
from backend.service.pms_client import PmsTimeout
from unittest.mock import AsyncMock


class FakePms:
    def __init__(self, room_types=None, rates=None, meal_plans=None, allocations=None):
        self.room_types = room_types or [
            {
                "hotelRoomTypeID": 7,
                "hotelID": 42,
                "roomType": "Deluxe Ocean View",
                "noOfRooms": 5,
                "adultSpace": 2,
                "childSpace": 1,
                "finAct": False,
            },
            {
                "hotelRoomTypeID": 8,
                "hotelID": 42,
                "roomType": "Single Standard",
                "adultSpace": 1,
                "childSpace": 0,
                "finAct": False,
                "noOfRooms": 2,
            },
        ]
        self.rates = rates or [
            {
                "hotelRatePlanID": 101,
                "roomTypeID": 7,
                "ratePlanName": "IBE Resident",
                "mealPlanID": 1,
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
        self.allocations = allocations or [{"id": 99, "hotelId": 42, "breakfast": True}]

    async def get_hotel_room_types(self, hotel_id: int):
        return self.room_types

    async def get_available_rooms(self, hotel_id: int, room_type_id: int, check_in: str, check_out: str):
        if hasattr(self, "get_json"):
            full_house = await self.get_json(
                "/api/ibe/full-house-availability",
                params={"hotelId": hotel_id},
            )
            if isinstance(full_house, list):
                for row in full_house:
                    if row.get("available") in (False, 0):
                        return []
            inventory = await self.get_json(
                "/api/ibe/room-type-availability",
                params={"hotelId": hotel_id},
            )
            if not inventory:
                return []
        else:
            inventory = await self.get_room_type_availability(hotel_id)
        matches = [
            row for row in inventory
            if row.get("hotelRoomTypeID", row.get("roomTypeID")) == room_type_id
        ]
        if hasattr(self, "get_json") and not isinstance(inventory, list):
            return []
        if matches and any(
            isinstance(row.get("noOfRooms"), int)
            and isinstance(row.get("sold"), int)
            and row["sold"] >= row["noOfRooms"]
            for row in matches
        ):
            return []
        if not matches:
            return []
        present_nights = {
            str(row.get("dt") or "")[:10]
            for row in matches
        }
        start = datetime.strptime(check_in[:10], "%Y-%m-%d").date()
        end = datetime.strptime(check_out[:10], "%Y-%m-%d").date()
        nights = []
        cursor = start
        while cursor < end:
            nights.append(cursor.isoformat())
            cursor += timedelta(days=1)
        if not set(nights).issubset(present_nights):
            return []
        return matches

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
    assert "Availability_Check_Agent_Flow.svg" in instructions
    assert "check_child_policy" in instructions
    assert "guest chooses a returned room type" in instructions
    assert "confirm_availability_summary" in instructions
    meal_index = instructions.index("meal plan")
    rate_index = instructions.index("rate plan")
    assert meal_index < rate_index


@pytest.mark.asyncio
async def test_check_child_policy_valid(session_ctx):
    from backend.tools.default_agent_tools import availability_check_agent_tools as availability_tools
    mock_search = AsyncMock(return_value=[{"text": "Children aged 0-12 are welcome.", "source_id": "src_1"}])
    availability_tools.search_hotel_information = mock_search
    tools = availability_check_agent_tools.build_tools(session_ctx)
    child_tool = next(t for t in tools if t.name == "check_child_policy")

    # Children aged 5 is within 0-12
    result = await child_tool.fn(adults=2, children=1, child_ages=[5])
    assert result["success"] is True
    assert result["data"]["policy_found"] is True
    assert result["data"]["adults"] == 2
    assert result["data"]["children"] == 1
    assert "state_writes" not in result
    mock_search.assert_awaited_once()


@pytest.mark.asyncio
async def test_check_child_policy_missing_documents_does_not_change_party(monkeypatch):
    from backend.tools.default_agent_tools import availability_check_agent_tools as availability_tools
    monkeypatch.setattr(availability_tools, "search_hotel_information", AsyncMock(return_value=[]))
    pms = FakePms()
    ctx = SessionContext(hotel_id=42, session_id="test-policy-missing", pms=pms)
    tools = availability_check_agent_tools.build_tools(ctx)
    child_tool = next(t for t in tools if t.name == "check_child_policy")

    result = await child_tool.fn(adults=2, children=1)
    assert result["success"] is True
    assert result["data"]["policy_found"] is False
    assert result["data"]["adults"] == 2
    assert result["data"]["children"] == 1
    assert "state_writes" not in result


@pytest.mark.asyncio
async def test_get_available_room_types_with_rates(session_ctx):
    tools = availability_check_agent_tools.build_tools(session_ctx)
    tool = next(t for t in tools if t.name == "get_available_room_types_with_rates")

    result = await tool.fn(
        check_in="2026-12-04",
        check_out="2026-12-06",
        adults=2,
        children=1,
        country="Sri Lanka",
    )
    assert result["success"] is True
    room_types = result["data"]["room_types"]
    assert len(room_types) == 1
    assert room_types[0]["room_type_id"] == 7
    assert room_types[0]["has_rateplans"] is True


@pytest.mark.asyncio
async def test_room_type_rates_can_match_hotel_room_type_id():
    pms = FakePms(rates=[
        {
            "hotelRatePlanID": 101,
            "hotelRoomTypeID": 7,
            "ratePlanName": "IBE Resident",
            "mealPlanID": 1,
            "rateDate": "2026-12-08",
        },
        {
            "hotelRatePlanID": 101,
            "hotelRoomTypeID": 7,
            "ratePlanName": "IBE Resident",
            "mealPlanID": 1,
            "rateDate": "2026-12-09",
        },
    ])

    result = await availability_check_agent_tools.get_available_room_types_with_rates(
        42,
        "2026-12-08",
        "2026-12-10",
        2,
        1,
        residency="local",
        pms=pms,
    )

    assert result["success"] is True
    assert result["data"]["count"] == 1
    assert result["data"]["room_types"][0]["room_type_id"] == 7
    assert result["data"]["reason"] is None


@pytest.mark.asyncio
async def test_search_stay_options_returns_stable_live_options():
    class SearchPms(FakePms):
        async def get_available_rooms(self, hotel_id, room_type_id, check_in, check_out):
            return [
                {"hotelRoomTypeID": room_type_id, "dt": "2026-12-04", "noOfRooms": 3},
            ]

    result = await availability_check_agent_tools.search_stay_options(
        42,
        "2026-12-04",
        "2026-12-06",
        2,
        1,
        pms=SearchPms(),
    )

    assert result["success"] is True
    assert result["data"]["fingerprint"]
    assert result["data"]["options"][0]["room_type_id"] == 7
    assert result["data"]["options"][0]["option_id"]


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
        residency="local",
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
        residency="local",
    )
    assert result["success"] is True
    assert result["data"]["availability_confirmed"] is True
    assert result["data"]["ready_for_booking"] is True
    assert "confirmation_token" in result["data"]


def test_country_residency_and_ibe_title_matching():
    assert classify_residency(" Sri Lanka ") == "local"
    assert classify_residency("United States") == "foreign"
    assert rate_plan_matches_residency("IBE Resident", "local")
    assert rate_plan_matches_residency(
        "Resident - IBE - Deluxe Room - Room Only - LKR",
        "local",
    )
    assert not rate_plan_matches_residency("IBE Non-Resident", "local")
    assert rate_plan_matches_residency("IBE Non Resident", "foreign")
    assert not rate_plan_matches_residency("Resident BAR", "local")


@pytest.mark.asyncio
async def test_country_recording_writes_residency(session_ctx):
    tool = next(
        t for t in availability_check_agent_tools.build_tools(session_ctx)
        if t.name == "record_guest_country"
    )
    result = await tool.fn(country="Sri Lanka")
    assert result["success"] is True
    assert result["state_writes"] == {"country": "Sri Lanka", "residency": "local"}


@pytest.mark.asyncio
async def test_room_and_meal_lookups_run_concurrently(monkeypatch):
    from backend.tools.default_agent_tools import availability_check_agent_tools as tools_module

    started = 0
    all_started = asyncio.Event()

    async def concurrent_result(value):
        nonlocal started
        started += 1
        if started == 3:
            all_started.set()
        await asyncio.wait_for(all_started.wait(), timeout=0.2)
        return value

    async def room_options(*args, **kwargs):
        return await concurrent_result({
            "success": True,
            "data": {
                "room_types": [{"room_type_id": 7, "meal_plan_ids": [1]}],
                "count": 1,
                "reason": None,
                "meal_plan_ids": [1],
            },
        })

    class ConcurrentPms(FakePms):
        async def get_meal_plans(self):
            return await concurrent_result(self.meal_plans)

        async def get_hotel_meal_allocations(self, hotel_id):
            return await concurrent_result(self.allocations)

    monkeypatch.setattr(tools_module, "get_available_room_types_with_rates", room_options)
    result = await tools_module.get_room_types_and_meal_plans(
        42,
        "2026-12-04",
        "2026-12-06",
        2,
        1,
        "Sri Lanka",
        pms=ConcurrentPms(),
    )
    assert result["success"] is True
    assert started == 3
    assert result["data"]["residency"] == "local"
    assert result["data"]["room_type_count"] == 1
    assert result["data"]["meal_plan_count"] == 1


@pytest.mark.asyncio
async def test_room_rate_options_require_ibe_title_matching_residency():
    pms = FakePms(rates=[
        {"hotelRatePlanID": 101, "roomTypeID": 7, "ratePlanName": "IBE Resident"},
        {"hotelRatePlanID": 102, "roomTypeID": 7, "ratePlanName": "IBE Non-Resident"},
        {"hotelRatePlanID": 103, "roomTypeID": 7, "ratePlanName": "Resident BAR"},
    ])
    result = await availability_check_agent_tools.get_available_room_types_with_rates(
        42,
        "2026-12-04",
        "2026-12-06",
        2,
        1,
        residency="local",
        pms=pms,
    )
    assert result["success"] is True
    assert result["data"]["room_types"][0]["rate_plan_ids"] == [101]


@pytest.mark.asyncio
async def test_rate_plan_agent_offers_only_full_stay_ibe_residency_match():
    class RatePlanPms(FakePms):
        async def get_json(self, path, params=None):
            return [
                {"hotelRatePlanID": 101, "roomTypeID": 7, "dt": "2026-12-04", "ratePlanName": "IBE Resident"},
                {"hotelRatePlanID": 101, "roomTypeID": 7, "dt": "2026-12-05", "ratePlanName": "IBE Resident"},
                {"hotelRatePlanID": 102, "roomTypeID": 7, "dt": "2026-12-04", "ratePlanName": "IBE Non-Resident"},
                {"hotelRatePlanID": 102, "roomTypeID": 7, "dt": "2026-12-05", "ratePlanName": "IBE Non-Resident"},
                {"hotelRatePlanID": 103, "roomTypeID": 7, "dt": "2026-12-04", "ratePlanName": "Resident BAR"},
                {"hotelRatePlanID": 103, "roomTypeID": 7, "dt": "2026-12-05", "ratePlanName": "Resident BAR"},
            ]

    ctx = SessionContext(hotel_id=42, session_id="rate-residency", pms=RatePlanPms())
    tools = ratePlan_Selection_agent_tools.build_tools(ctx)
    offer = next(t for t in tools if t.name == "offer_rate_plans")
    result = await offer.fn(
        room_type_id=7,
        check_in="2026-12-04",
        check_out="2026-12-06",
        residency="local",
    )
    assert result["success"] is True
    assert result["data"]["rate_plan_ids"] == [101]

    select = next(t for t in tools if t.name == "select_rate_plan")
    rejected = await select.fn(rate_plan_id=102, room_type_id=7, residency="local")
    assert rejected["success"] is False
    assert rejected["error"]["code"] == "rate_plan_not_offered"


@pytest.mark.asyncio
async def test_meal_plan_agent_filters_for_selected_room_dates_and_residency():
    class MealPlanPms(FakePms):
        async def get_hotel_rateplans_availability(self, hotel_id, start_date, end_date, **kwargs):
            return [
                {"hotelRatePlanID": 101, "roomTypeID": 7, "dt": "2026-12-04", "ratePlanName": "IBE Resident", "mealPlanID": 1},
                {"hotelRatePlanID": 101, "roomTypeID": 7, "dt": "2026-12-05", "ratePlanName": "IBE Resident", "mealPlanID": 1},
                {"hotelRatePlanID": 102, "roomTypeID": 7, "dt": "2026-12-04", "ratePlanName": "IBE Non-Resident", "mealPlanID": 2},
                {"hotelRatePlanID": 102, "roomTypeID": 7, "dt": "2026-12-05", "ratePlanName": "IBE Non-Resident", "mealPlanID": 2},
            ]

        async def get_meal_plans(self):
            return [
                {"mealPlanID": 1, "mealPlan": "Resident Breakfast"},
                {"mealPlanID": 2, "mealPlan": "Foreign Breakfast"},
            ]

    result = await mealplan_selection_agent_tools.offer_hotel_meal_plans(
        hotel_id=42,
        room_type_id=7,
        check_in="2026-12-04",
        check_out="2026-12-06",
        residency="local",
        pms=MealPlanPms(),
    )
    assert result["success"] is True
    assert [plan["meal_plan_id"] for plan in result["meal_plans"]] == [1]


@pytest.mark.asyncio
async def test_missing_room_and_full_house_rows_are_unverified():
    class EmptyInventoryPms(FakePms):
        async def get_json(self, path, params=None):
            return []

    pms = EmptyInventoryPms()
    result = await availability_check_agent_tools.check_room_availability(
        42, "2026-12-04", "2026-12-08", 7, pms=pms
    )
    assert result["success"] is True
    assert result["available"] is False
    assert result["reason"] == "room_type_unavailable"


@pytest.mark.asyncio
async def test_partial_inventory_rows_are_unverified_for_missing_nights():
    class PartialInventoryPms(FakePms):
        async def get_json(self, path, params=None):
            if "room-type-availability" in path:
                return [{"hotelID": 42, "hotelRoomTypeID": 7, "dt": "2026-12-04", "sold": 1}]
            return []

    result = await availability_check_agent_tools.check_room_availability(
        42, "2026-12-04", "2026-12-08", 7, pms=PartialInventoryPms()
    )
    assert result["success"] is True
    assert result["available"] is False
    assert result["reason"] == "room_type_unavailable"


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
    assert result["reason"] == "room_type_unavailable"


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
    result = await tool.fn("2026-12-04", "2026-12-08", 7, 2)
    assert result["success"] is False
    assert result["error"]["kind"] == "transient"
    assert result["error"]["retryable"] is True


@pytest.mark.asyncio
async def test_check_child_policy_uses_rag_even_if_ibe_policy_present(monkeypatch):
    from backend.tools.default_agent_tools import availability_check_agent_tools as availability_tools
    monkeypatch.setattr(availability_tools, "search_hotel_information", AsyncMock(return_value=[{"text": "Children welcome."}]))
    pms = FakePms()
    ctx = SessionContext(hotel_id=42, session_id="test-no-policy", pms=pms)
    tools = availability_check_agent_tools.build_tools(ctx)
    child_tool = next(t for t in tools if t.name == "check_child_policy")

    result = await child_tool.fn(adults=2, children=1, child_ages=[5])
    assert result["success"] is True
    assert result["data"]["policy_found"] is True
    assert result["data"]["adults"] == 2
    assert result["data"]["children"] == 1


@pytest.mark.asyncio
async def test_room_types_with_rates_reports_reason_when_party_does_not_fit():
    pms = FakePms()
    pms.room_types = [
        {"hotelRoomTypeID": 7, "roomType": "Double", "adultSpace": 2, "childSpace": 0, "noOfRooms": 5, "finAct": False},
    ]

    async def rateplans(hotel_id, start_date, end_date, **kwargs):
        return [{"roomTypeID": 7}]

    pms.get_hotel_rateplans_availability = rateplans
    ctx = SessionContext(hotel_id=42, session_id="test-no-fit", pms=pms)
    tool = next(t for t in availability_check_agent_tools.build_tools(ctx) if t.name == "get_available_room_types_with_rates")

    result = await tool.fn(
        check_in="2099-12-05",
        check_out="2099-12-08",
        adults=2,
        children=1,
        country="Sri Lanka",
    )
    assert result["success"] is True
    assert result["data"]["count"] == 0
    assert result["data"]["reason"] == "no_room_type_fits_party"
    assert result["data"]["rejected_room_types"][0]["name"] == "Double"


@pytest.mark.asyncio
async def test_room_types_with_rates_reports_reason_when_no_rate_plan():
    pms = FakePms()
    pms.room_types = [
        {"hotelRoomTypeID": 7, "roomType": "Double", "adultSpace": 2, "childSpace": 1, "noOfRooms": 5, "finAct": False},
    ]

    async def rateplans(hotel_id, start_date, end_date, **kwargs):
        return [{"roomTypeID": 99}]

    pms.get_hotel_rateplans_availability = rateplans
    ctx = SessionContext(hotel_id=42, session_id="test-no-rate", pms=pms)
    tool = next(t for t in availability_check_agent_tools.build_tools(ctx) if t.name == "get_available_room_types_with_rates")

    result = await tool.fn(
        check_in="2099-12-05",
        check_out="2099-12-08",
        adults=2,
        children=1,
        country="Sri Lanka",
    )
    assert result["data"]["count"] == 0
    assert result["data"]["reason"] == "no_rate_plan_for_dates"


@pytest.mark.asyncio
async def test_finact_true_means_deactivated_room_type():
    # HotelMate FinAct=true marks a record as deactivated; false/null means active.
    pms = FakePms()
    pms.room_types = [
        {"hotelRoomTypeID": 1, "roomType": "Active", "adultSpace": 3, "childSpace": 1, "finAct": False},
        {"hotelRoomTypeID": 2, "roomType": "Unflagged", "adultSpace": 3, "childSpace": 1},
        {"hotelRoomTypeID": 3, "roomType": "Deactivated", "adultSpace": 3, "childSpace": 1, "finAct": True},
    ]
    ctx = SessionContext(hotel_id=42, session_id="test-finact", pms=pms)
    tool = next(t for t in availability_check_agent_tools.build_tools(ctx) if t.name == "list_available_room_types")

    result = await tool.fn(adults=2, children=1)
    assert [r["name"] for r in result["data"]["room_types"]] == ["Active", "Unflagged"]
