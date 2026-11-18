from unittest.mock import AsyncMock

import pytest

from backend.agents.default import MealPlan_Selection_agent
from backend.tools.default_agent_tools import mealplan_selection_agent_tools


@pytest.mark.asyncio
async def test_offer_hotel_meal_plans_normalizes_pms_rows(monkeypatch):
    monkeypatch.setattr(
        mealplan_selection_agent_tools,
        "fetch_hotel_meal_plans",
        AsyncMock(return_value=[
            {
                "mealPlanID": 1,
                "mealPlan": "Bed and Breakfast",
                "breakFast": True,
                "lunch": False,
                "dinner": False,
                "ai": False,
                "shortCode": "BB",
            },
            {
                "mealPlanID": 2,
                "mealPlan": "All Inclusive",
                "breakFast": True,
                "lunch": True,
                "dinner": True,
                "ai": True,
                "shortCode": "AI",
            },
        ]),
    )

    result = await mealplan_selection_agent_tools.offer_hotel_meal_plans()

    assert result["success"] is True
    assert result["count"] == 2
    assert result["meal_plans"][0]["meal_plan_id"] == 1
    assert result["meal_plans"][0]["short_code"] == "BB"
    assert result["meal_plans"][1]["all_inclusive"] is True


@pytest.mark.asyncio
async def test_select_hotel_meal_plan_requires_live_pms_plan(monkeypatch):
    monkeypatch.setattr(
        mealplan_selection_agent_tools,
        "fetch_meal_plan_detail",
        AsyncMock(return_value={
            "mealPlanID": 2,
            "mealPlan": "All Inclusive",
            "breakFast": True,
            "lunch": True,
            "dinner": True,
            "ai": True,
            "shortCode": "AI",
        }),
    )

    result = await mealplan_selection_agent_tools.select_hotel_meal_plan(2)

    assert result["success"] is True
    assert result["selected"]["meal_plan_id"] == 2
    assert result["confirmed_in_booking"] is False


@pytest.mark.asyncio
async def test_select_hotel_meal_plan_rejects_invalid_id_without_pms(monkeypatch):
    fetch_detail = AsyncMock()
    monkeypatch.setattr(
        mealplan_selection_agent_tools,
        "fetch_meal_plan_detail",
        fetch_detail,
    )

    result = await mealplan_selection_agent_tools.select_hotel_meal_plan(0)

    assert result["success"] is False
    assert result["selected"] is None
    assert "positive integer" in result["error"]
    assert fetch_detail.await_count == 0


@pytest.mark.asyncio
async def test_select_hotel_meal_plan_reports_pms_error(monkeypatch):
    monkeypatch.setattr(
        mealplan_selection_agent_tools,
        "fetch_meal_plan_detail",
        AsyncMock(side_effect=mealplan_selection_agent_tools.PMSMealPlanError(
            "HotelMate PMS meal-plan detail lookup failed."
        )),
    )

    result = await mealplan_selection_agent_tools.select_hotel_meal_plan(99)

    assert result["success"] is False
    assert result["selected"] is None
    assert "meal-plan" in result["error"]


@pytest.mark.asyncio
async def test_remove_hotel_meal_plan_is_unconfirmed():
    result = await mealplan_selection_agent_tools.remove_hotel_meal_plan(2)

    assert result["success"] is True
    assert result["removed_meal_plan_id"] == 2
    assert result["removed"] is True
    assert result["confirmed_in_booking"] is False


@pytest.mark.asyncio
async def test_remove_hotel_meal_plan_rejects_invalid_id():
    result = await mealplan_selection_agent_tools.remove_hotel_meal_plan(-1)

    assert result["success"] is False
    assert result["removed"] is None


def test_meal_plan_agent_exports_tools():
    assert MealPlan_Selection_agent.MEAL_PLAN_SELECTION_AGENT_NAME == "Meal Plan Selection"
    assert MealPlan_Selection_agent.MEAL_PLAN_SELECTION_AGENT_TOOLS == (
        mealplan_selection_agent_tools.offer_hotel_meal_plans,
        mealplan_selection_agent_tools.select_hotel_meal_plan,
        mealplan_selection_agent_tools.remove_hotel_meal_plan,
)
