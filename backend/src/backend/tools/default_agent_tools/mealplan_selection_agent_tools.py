from typing import Any

import httpx

from backend.config import PMS_ACCESS_TOKEN, PMS_API_BASE_URL


class PMSMealPlanError(RuntimeError):
    pass


def _validate_meal_plan_id(meal_plan_id: int) -> None:
    if isinstance(meal_plan_id, bool) or not isinstance(meal_plan_id, int) or meal_plan_id <= 0:
        raise ValueError("meal_plan_id must be a positive integer.")


def _meal_plan_headers() -> dict[str, str]:
    if not PMS_API_BASE_URL:
        raise PMSMealPlanError("HotelMate PMS base URL is not configured.")
    if not PMS_ACCESS_TOKEN:
        raise PMSMealPlanError("HotelMate PMS access token is not configured.")
    return {
        "Accept": "application/json",
        "Authorization": f"Bearer {PMS_ACCESS_TOKEN}",
    }


def _public_meal_plan(meal_plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "meal_plan_id": meal_plan["mealPlanID"],
        "name": meal_plan.get("mealPlan"),
        "breakfast": meal_plan.get("breakFast"),
        "lunch": meal_plan.get("lunch"),
        "dinner": meal_plan.get("dinner"),
        "all_inclusive": meal_plan.get("ai"),
        "short_code": meal_plan.get("shortCode"),
    }


async def fetch_hotel_meal_plans() -> list[dict[str, Any]]:
    """Fetch the hotel meal-plan master list from the PMS."""
    headers = _meal_plan_headers()
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{PMS_API_BASE_URL}/api/mealplan",
                headers=headers,
            )
    except httpx.RequestError as exc:
        raise PMSMealPlanError("Unable to connect to the HotelMate PMS.") from exc

    if not response.is_success:
        raise PMSMealPlanError(
            f"HotelMate PMS meal-plan lookup failed with HTTP {response.status_code}."
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise PMSMealPlanError("HotelMate PMS returned invalid meal-plan JSON.") from exc
    if not isinstance(payload, list):
        raise PMSMealPlanError("HotelMate PMS returned an invalid meal-plan list.")

    meal_plans: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            raise PMSMealPlanError("HotelMate PMS returned a malformed meal plan.")
        meal_plan_id = item.get("mealPlanID")
        if isinstance(meal_plan_id, bool) or not isinstance(meal_plan_id, int) or meal_plan_id <= 0:
            raise PMSMealPlanError("HotelMate PMS returned a meal plan without a valid ID.")
        meal_plans.append(item)
    return meal_plans


async def fetch_meal_plan_detail(meal_plan_id: int) -> dict[str, Any]:
    """Fetch one meal-plan master record from the PMS."""
    _validate_meal_plan_id(meal_plan_id)
    headers = _meal_plan_headers()
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{PMS_API_BASE_URL}/api/mealplan/{meal_plan_id}",
                headers=headers,
            )
    except httpx.RequestError as exc:
        raise PMSMealPlanError("Unable to connect to the HotelMate PMS.") from exc

    if not response.is_success:
        raise PMSMealPlanError(
            f"HotelMate PMS meal-plan detail lookup failed with HTTP {response.status_code}."
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise PMSMealPlanError("HotelMate PMS returned invalid meal-plan JSON.") from exc
    if not isinstance(payload, dict):
        raise PMSMealPlanError("HotelMate PMS returned an invalid meal-plan record.")

    returned_id = payload.get("mealPlanID")
    if returned_id != meal_plan_id:
        raise PMSMealPlanError("HotelMate PMS returned a different meal-plan record.")
    return payload


async def offer_hotel_meal_plans() -> dict[str, Any]:
    """List available meal plans for the guest."""
    try:
        meal_plans = await fetch_hotel_meal_plans()
    except (PMSMealPlanError, ValueError) as exc:
        return {"success": False, "error": str(exc), "meal_plans": [], "count": 0}

    public_plans = [_public_meal_plan(item) for item in meal_plans]
    return {
        "success": True,
        "meal_plans": public_plans,
        "count": len(public_plans),
    }


async def select_hotel_meal_plan(meal_plan_id: int) -> dict[str, Any]:
    """Validate a PMS meal plan before booking."""
    try:
        _validate_meal_plan_id(meal_plan_id)
        meal_plan = await fetch_meal_plan_detail(meal_plan_id)
    except (PMSMealPlanError, ValueError) as exc:
        return {"success": False, "error": str(exc), "selected": None}

    return {
        "success": True,
        "selected": _public_meal_plan(meal_plan),
        "confirmed_in_booking": False,
    }


async def remove_hotel_meal_plan(meal_plan_id: int) -> dict[str, Any]:
    """Remove a meal-plan selection before the booking is confirmed."""
    try:
        _validate_meal_plan_id(meal_plan_id)
    except ValueError as exc:
        return {"success": False, "error": str(exc), "removed": None}
    return {
        "success": True,
        "removed_meal_plan_id": meal_plan_id,
        "removed": True,
        "confirmed_in_booking": False,
    }