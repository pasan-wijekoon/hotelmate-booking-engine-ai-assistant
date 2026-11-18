from unittest.mock import AsyncMock

import pytest

from backend.agents.default import RatePlan_Selection_agent
from backend.tools.default_agent_tools import ratePlan_Selection_agent_tools


@pytest.mark.asyncio
async def test_offer_hotel_rate_plans_normalizes_pms_rows(monkeypatch):
    monkeypatch.setattr(
        ratePlan_Selection_agent_tools,
        "fetch_hotel_rate_plans",
        AsyncMock(
            return_value=[
                {
                    "recordID": 101,
                    "hotelRatePlanID": 7,
                    "defaultRate": 150.0,
                    "pax1": 150.0,
                    "pax2": 200.0,
                    "child": 75.0,
                    "roomTypeID": 3,
                    "sellMode": "PerRoom",
                    "rateMode": "Daily",
                    "currencyCode": "USD",
                }
            ]
        ),
    )

    result = await ratePlan_Selection_agent_tools.offer_hotel_rate_plans(42)

    assert result["success"] is True
    assert result["count"] == 1
    assert result["rate_plans"][0]["rate_plan_id"] == 7
    assert result["rate_plans"][0]["room_type_id"] == 3
    assert result["rate_plans"][0]["currency_code"] == "USD"


@pytest.mark.asyncio
async def test_offer_hotel_rate_plans_rejects_invalid_hotel_without_pms(monkeypatch):
    fetch = AsyncMock()
    monkeypatch.setattr(
        ratePlan_Selection_agent_tools,
        "fetch_hotel_rate_plans",
        fetch,
    )

    result = await ratePlan_Selection_agent_tools.offer_hotel_rate_plans(0)

    assert result["success"] is False
    assert result["rate_plans"] == []
    assert "positive integer" in result["error"]
    assert fetch.await_count == 0


@pytest.mark.asyncio
async def test_calculate_hotel_rate_normalizes_live_response(monkeypatch):
    fetch = AsyncMock(
        return_value={
            "hotelId": 42,
            "ratePlanId": 7,
            "currencyCode": "USD",
            "mealPlanId": 2,
            "roomTypeId": 3,
            "startDate": "2026-12-10T00:00:00",
            "endDate": "2026-12-12T00:00:00",
            "paxCount": 2,
            "totalDays": 2,
            "totalRate": 400.0,
            "averageRate": 200.0,
            "childRate": 75.0,
            "dailyRates": [
                {"date": "2026-12-10", "rate": 200.0},
                {"date": "2026-12-11", "rate": 200.0},
            ],
        }
    )
    monkeypatch.setattr(
        ratePlan_Selection_agent_tools,
        "_get_pms_json",
        fetch,
    )

    result = await ratePlan_Selection_agent_tools.calculate_hotel_rate(
        hotel_id=42,
        rate_plan_id=7,
        currency_code="USD",
        meal_plan_id=2,
        room_type_id=3,
        start_date="2026-12-10",
        end_date="2026-12-12",
        pax_count=2,
    )

    assert result["success"] is True
    assert result["calculation"]["total_rate"] == 400.0
    assert result["calculation"]["average_rate"] == 200.0
    assert len(result["calculation"]["daily_rates"]) == 2
    fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_calculate_hotel_rate_rejects_invalid_stay_without_pms(monkeypatch):
    fetch = AsyncMock()
    monkeypatch.setattr(
        ratePlan_Selection_agent_tools,
        "_get_pms_json",
        fetch,
    )

    result = await ratePlan_Selection_agent_tools.calculate_hotel_rate(
        hotel_id=42,
        rate_plan_id=7,
        start_date="2026-12-12",
        end_date="2026-12-10",
    )

    assert result["success"] is False
    assert result["calculation"] is None
    assert "end_date" in result["error"]
    assert fetch.await_count == 0


@pytest.mark.asyncio
async def test_select_hotel_rate_plan_requires_live_pms_plan(monkeypatch):
    monkeypatch.setattr(
        ratePlan_Selection_agent_tools,
        "fetch_hotel_rate_plans",
        AsyncMock(
            return_value=[
                {
                    "recordID": 101,
                    "hotelRatePlanID": 7,
                    "defaultRate": 150.0,
                    "roomTypeID": 3,
                }
            ]
        ),
    )

    result = await ratePlan_Selection_agent_tools.select_hotel_rate_plan(42, 7)

    assert result["success"] is True
    assert result["selected"]["rate_plan_id"] == 7
    assert result["confirmed_in_booking"] is False


@pytest.mark.asyncio
async def test_select_hotel_rate_plan_rejects_unknown_plan(monkeypatch):
    monkeypatch.setattr(
        ratePlan_Selection_agent_tools,
        "fetch_hotel_rate_plans",
        AsyncMock(return_value=[{"hotelRatePlanID": 7}]),
    )

    result = await ratePlan_Selection_agent_tools.select_hotel_rate_plan(42, 99)

    assert result["success"] is False
    assert result["selected"] is None
    assert "not available" in result["error"]


@pytest.mark.asyncio
async def test_select_hotel_rate_plan_rejects_invalid_id_without_pms(monkeypatch):
    fetch = AsyncMock()
    monkeypatch.setattr(
        ratePlan_Selection_agent_tools,
        "fetch_hotel_rate_plans",
        fetch,
    )

    result = await ratePlan_Selection_agent_tools.select_hotel_rate_plan(42, 0)

    assert result["success"] is False
    assert result["selected"] is None
    assert "positive integer" in result["error"]
    assert fetch.await_count == 0


@pytest.mark.asyncio
async def test_remove_hotel_rate_plan_is_unconfirmed():
    result = await ratePlan_Selection_agent_tools.remove_hotel_rate_plan(7)

    assert result["success"] is True
    assert result["removed_rate_plan_id"] == 7
    assert result["removed"] is True
    assert result["confirmed_in_booking"] is False


@pytest.mark.asyncio
async def test_remove_hotel_rate_plan_rejects_invalid_id():
    result = await ratePlan_Selection_agent_tools.remove_hotel_rate_plan(-1)

    assert result["success"] is False
    assert result["removed"] is None


def test_rate_plan_agent_exports_tools():
    assert RatePlan_Selection_agent.RATE_PLAN_SELECTION_AGENT_NAME == "Rate Plan Selection"
    assert RatePlan_Selection_agent.RATE_PLAN_SELECTION_AGENT_TOOLS == (
        ratePlan_Selection_agent_tools.offer_hotel_rate_plans,
        ratePlan_Selection_agent_tools.calculate_hotel_rate,
        ratePlan_Selection_agent_tools.select_hotel_rate_plan,
        ratePlan_Selection_agent_tools.remove_hotel_rate_plan,
    )
