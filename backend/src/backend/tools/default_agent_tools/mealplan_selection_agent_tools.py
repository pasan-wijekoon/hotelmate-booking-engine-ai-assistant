from typing import Any

import httpx

from backend.config import PMS_ACCESS_TOKEN, PMS_API_BASE_URL
from backend.tools.default_agent_tools.ratePlan_Selection_agent_tools import (
    PMSRatePlanError,
    fetch_hotel_rate_plans,
)


class PMSMealPlanError(RuntimeError):
    pass


def _validate_meal_plan_id(meal_plan_id: int) -> None:
    if isinstance(meal_plan_id, bool) or not isinstance(meal_plan_id, int) or meal_plan_id <= 0:
        raise ValueError("meal_plan_id must be a positive integer.")


def _validate_meal_plan_record(
    payload: dict[str, Any],
    expected_id: int | None = None,
) -> None:
    meal_plan_id = payload.get("mealPlanID")
    if isinstance(meal_plan_id, bool) or not isinstance(meal_plan_id, int) or meal_plan_id <= 0:
        raise PMSMealPlanError("HotelMate PMS returned a meal plan without a valid ID.")
    if expected_id is not None and meal_plan_id != expected_id:
        raise PMSMealPlanError("HotelMate PMS returned a different meal-plan record.")
    for field in ("mealPlan", "shortCode"):
        value = payload.get(field)
        if value is not None and not isinstance(value, str):
            raise PMSMealPlanError(f"HotelMate PMS returned a malformed {field} value.")
    for field in ("breakFast", "lunch", "dinner", "ai"):
        value = payload.get(field)
        if value is not None and not isinstance(value, bool):
            raise PMSMealPlanError(f"HotelMate PMS returned a malformed {field} value.")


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
        "meal_plan_id": meal_plan.get("mealPlanID"),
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
        _validate_meal_plan_record(item)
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

    _validate_meal_plan_record(payload, expected_id=meal_plan_id)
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


async def offer_hotel_meal_plans_for_rate_plans(
    hotel_id: int,
    rate_plan_ids: list[int],
) -> dict[str, Any]:
    """Return meal plans associated with currently available hotel rate plans."""
    try:
        validate_positive_int(hotel_id, "hotel_id")
        if not isinstance(rate_plan_ids, list) or not rate_plan_ids:
            raise ValueError("rate_plan_ids must contain at least one positive integer.")
        if any(
            isinstance(rate_plan_id, bool)
            or not isinstance(rate_plan_id, int)
            or rate_plan_id <= 0
            for rate_plan_id in rate_plan_ids
        ):
            raise ValueError("rate_plan_ids must contain only positive integers.")
        if len(set(rate_plan_ids)) != len(rate_plan_ids):
            raise ValueError("rate_plan_ids must not contain duplicates.")

        rate_plans = await fetch_hotel_rate_plans(hotel_id)
        requested_rate_ids = set(rate_plan_ids)
        found_rate_ids: set[int] = set()
        associated_meal_ids: set[int] = set()
        for rate_plan in rate_plans:
            row_hotel_id = rate_plan.get("hotelID")
            if row_hotel_id is not None:
                if (
                    isinstance(row_hotel_id, bool)
                    or not isinstance(row_hotel_id, int)
                    or row_hotel_id <= 0
                ):
                    raise PMSRatePlanError(
                        "HotelMate PMS returned a rate plan without a valid hotel ID."
                    )
                if row_hotel_id != hotel_id:
                    continue
            rate_plan_id = (
                rate_plan.get("hotelRatePlanID")
                or rate_plan.get("ratePlanID")
                or rate_plan.get("rateCodeId")
            )
            if (
                isinstance(rate_plan_id, bool)
                or not isinstance(rate_plan_id, int)
                or rate_plan_id <= 0
            ):
                raise PMSRatePlanError(
                    "HotelMate PMS returned a rate plan without a valid ID."
                )
            if rate_plan_id not in requested_rate_ids:
                continue
            found_rate_ids.add(rate_plan_id)
            meal_plan_id = rate_plan.get("mealPlanID")
            if meal_plan_id is None:
                continue
            if (
                isinstance(meal_plan_id, bool)
                or not isinstance(meal_plan_id, int)
                or meal_plan_id <= 0
            ):
                raise PMSRatePlanError(
                    "HotelMate PMS returned a malformed meal-plan association."
                )
            associated_meal_ids.add(meal_plan_id)
        if found_rate_ids != requested_rate_ids:
            raise PMSRatePlanError(
                "A rate plan verified for this stay is no longer available for the hotel."
            )

        meal_plans = await fetch_hotel_meal_plans()
    except (PMSMealPlanError, PMSRatePlanError, ValueError) as exc:
        return {"success": False, "error": str(exc), "meal_plans": [], "count": 0}

    available_meals = [
        _public_meal_plan(plan)
        for plan in meal_plans
        if plan["mealPlanID"] in associated_meal_ids
    ]
    return {
        "success": True,
        "meal_plans": available_meals,
        "count": len(available_meals),
        "rate_plan_ids": sorted(requested_rate_ids),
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


from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    success_envelope,
    validate_positive_int,
)


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build context-bound meal plan tools."""
    hotel_id = ctx.hotel_id
    verified_meal_plan_ids: set[int] | None = None

    async def offer_meal_plans(rate_plan_ids: list[int]) -> dict[str, Any]:
        """List meal plans associated with the validated rate plans."""
        nonlocal verified_meal_plan_ids
        res = await offer_hotel_meal_plans_for_rate_plans(
            hotel_id=hotel_id,
            rate_plan_ids=rate_plan_ids,
        )
        if res.get("success"):
            verified_meal_plan_ids = {
                plan["meal_plan_id"]
                for plan in res["meal_plans"]
                if isinstance(plan.get("meal_plan_id"), int)
                and not isinstance(plan.get("meal_plan_id"), bool)
            }
            return success_envelope(data=res)
        return error_envelope("meal_plans_error", res.get("error", "Error"), meta=res)

    async def select_meal_plan(meal_plan_id: int) -> dict[str, Any]:
        """Validate and select a meal plan."""
        try:
            _validate_meal_plan_id(meal_plan_id)
        except ValueError as exc:
            return error_envelope(
                "validation_error",
                str(exc),
                kind="validation",
                retryable=False,
            )
        if verified_meal_plan_ids is None or meal_plan_id not in verified_meal_plan_ids:
            return error_envelope(
                "meal_plan_not_available",
                "The meal plan was not listed for the currently validated rate plans.",
                kind="business_rule",
                retryable=False,
            )
        res = await select_hotel_meal_plan(meal_plan_id=meal_plan_id)
        if res.get("success"):
            # Indicate that rate recalculation is recommended after meal plan selection
            name = res.get("selected", {}).get("name") if isinstance(res.get("selected"), dict) else None
            writes = {"meal_plan_id": meal_plan_id}
            if isinstance(name, str) and name:
                writes["meal_plan"] = name
            return success_envelope(
                data=res,
                meta={"needs": ["recalculate_rate"]},
                state_writes=writes,
            )
        return error_envelope("select_meal_plan_error", res.get("error", "Error"), meta=res)

    async def find_mealplans_for_rateplans(rate_plan_ids: list[int] | None = None) -> dict[str, Any]:
        """Parallel step: finds available meal plans for given rate plans from PMS."""
        try:
            meal_plans = await ctx.pms.get_meal_plans()
            allocations = await ctx.pms.get_hotel_meal_allocations(hotel_id)
        except Exception as exc:
            return error_envelope("meal_plans_fetch_failed", str(exc), kind="transient", retryable=True)

        matching_plans = []
        for m in meal_plans:
            m_id = m.get("mealPlanID")
            matching_plans.append({
                "meal_plan_id": m_id,
                "name": m.get("mealPlan") or m.get("shortCode") or f"Meal Plan {m_id}",
                "breakfast": bool(m.get("breakFast")),
                "lunch": bool(m.get("lunch")),
                "dinner": bool(m.get("dinner")),
                "all_inclusive": bool(m.get("ai")),
                "short_code": m.get("shortCode"),
            })

        return success_envelope(
            data={
                "meal_plans": matching_plans,
                "count": len(matching_plans),
                "rate_plan_ids": rate_plan_ids or [],
            }
        )

    async def remove_meal_plan(meal_plan_id: int) -> dict[str, Any]:
        """Remove a selected meal plan."""
        res = await remove_hotel_meal_plan(meal_plan_id=meal_plan_id)
        if res.get("success"):
            return success_envelope(data=res, meta={"needs": ["recalculate_rate"]})
        return error_envelope("remove_meal_plan_error", res.get("error", "Error"), meta=res)

    return [
        ToolDefinition(
            name="find_mealplans_for_rateplans",
            description=(
                "Parallel step: finds available meal plans for the rateplans from the rateplan agent. "
                "Inputs: rate_plan_ids (optional list of int). "
                "Output: meal_plans list with meal_plan_id, name, inclusions, and count."
            ),
            fn=find_mealplans_for_rateplans,
        ),
        ToolDefinition(
            name="offer_meal_plans",
            description=(
                "Lists meal plans associated with the currently validated rate plans. "
                "Inputs: rate_plan_ids (array of positive integers from the live rate check). "
                "Output: meal_plans list with meal_plan_id, name, and short_code."
            ),
            fn=offer_meal_plans,
            parameters_schema={
                "type": "object",
                "properties": {
                    "rate_plan_ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "minItems": 1,
                    },
                },
                "required": ["rate_plan_ids"],
            },
        ),
        ToolDefinition(
            name="select_meal_plan",
            description=(
                "Validates and selects a meal plan for the stay. "
                "Inputs: meal_plan_id (int). "
                "Output: selected meal plan and recalculation requirement."
            ),
            fn=select_meal_plan,
        ),
        ToolDefinition(
            name="remove_meal_plan",
            description=(
                "Removes a chosen meal plan. "
                "Inputs: meal_plan_id (int). "
                "Output: confirmation of removal."
            ),
            fn=remove_meal_plan,
        ),
    ]