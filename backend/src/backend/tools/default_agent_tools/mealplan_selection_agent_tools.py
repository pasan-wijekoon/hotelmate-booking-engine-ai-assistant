"""Hotel meal-plan discovery and selection tools."""

from typing import Any

import httpx

from backend.config import PMS_ACCESS_TOKEN, PMS_API_BASE_URL
from backend.service.pms_client import PmsClient, default_pms_client, PmsError
from backend.service.state_service import default_state_service
from backend.tools.default_agent_tools.availability_check_agent_tools import rate_plan_coverage
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    rate_plan_matches_residency,
    success_envelope,
    validate_positive_int,
    validate_stay_dates,
)


class PMSMealPlanError(RuntimeError):
    """Raised when meal-plan data is malformed or unavailable."""


def _rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("items", "data", "result", "results", "value", "$values"):
            if isinstance(payload.get(key), list):
                return [row for row in payload[key] if isinstance(row, dict)]
        return [payload]
    return []


def _meal_id(row: dict[str, Any]) -> int | None:
    value = row.get("mealPlanID", row.get("mealPlanId"))
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _rate_id(row: dict[str, Any]) -> int | None:
    value = row.get("hotelRatePlanID", row.get("ratePlanID", row.get("ratePlanId")))
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _validate_meal_plan_record(row: dict[str, Any]) -> dict[str, Any]:
    meal_id = _meal_id(row)
    if meal_id is None:
        raise PMSMealPlanError("PMS meal plan is missing a valid meal-plan ID.")
    name = row.get("mealPlan") or row.get("mealPlanName") or row.get("name")
    if not isinstance(name, str) or not name.strip():
        raise PMSMealPlanError("PMS meal plan is missing a name.")
    inclusions: dict[str, bool] = {}
    for key in ("breakFast", "breakfast", "lunch", "dinner", "ai", "allInclusive"):
        if key in row and not isinstance(row[key], bool):
            raise PMSMealPlanError(f"PMS meal-plan field '{key}' must be boolean.")
    inclusions["breakfast"] = bool(row.get("breakFast", row.get("breakfast", False)))
    inclusions["lunch"] = bool(row.get("lunch", False))
    inclusions["dinner"] = bool(row.get("dinner", False))
    inclusions["all_inclusive"] = bool(row.get("ai", row.get("allInclusive", False)))
    return {
        "meal_plan_id": meal_id,
        "name": name.strip(),
        "short_code": row.get("shortCode") or row.get("code"),
        **inclusions,
    }


async def fetch_hotel_rate_plans(
    hotel_id: int,
    pms: PmsClient | None = None,
) -> list[dict[str, Any]]:
    validate_positive_int(hotel_id, "hotel_id")
    return _rows(await (pms or default_pms_client).get_json(
        f"/api/hotelrateplans/hotel/{hotel_id}"
    ))


async def fetch_hotel_meal_plans(
    hotel_id: int | None = None,
    pms: PmsClient | None = None,
) -> list[dict[str, Any]]:
    client = pms or default_pms_client
    plans = _rows(await client.get_meal_plans())
    if hotel_id is None:
        return plans
    validate_positive_int(hotel_id, "hotel_id")
    return plans


async def fetch_meal_plan_detail(
    meal_plan_id: int,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    validate_positive_int(meal_plan_id, "meal_plan_id")
    client = pms
    if client is None:
        client = PmsClient(
            base_url=PMS_API_BASE_URL,
            access_token=PMS_ACCESS_TOKEN,
        )
    try:
        result = await client.get_meal_plan_detail(meal_plan_id)
    except PmsError as exc:
        raise PMSMealPlanError(f"HotelMate PMS meal-plan detail lookup failed: {exc}") from exc
    if not isinstance(result, dict):
        raise PMSMealPlanError("HotelMate PMS returned an invalid meal-plan detail.")
    if _meal_id(result) is None:
        raise PMSMealPlanError("HotelMate PMS returned a meal plan without a valid ID.")
    return result


async def offer_hotel_meal_plans(
    rate_plan_ids: list[int] | None = None,
    hotel_id: int | None = None,
    pms: PmsClient | None = None,
    room_type_id: int | None = None,
    check_in: str | None = None,
    check_out: str | None = None,
    residency: str | None = None,
) -> dict[str, Any]:
    try:
        client = pms or default_pms_client
        date_meal_ids: set[int] | None = None
        if hotel_id is not None:
            validate_positive_int(hotel_id, "hotel_id")
        if rate_plan_ids is not None:
            if not isinstance(rate_plan_ids, list) or any(
                isinstance(item, bool) or not isinstance(item, int) or item <= 0
                for item in rate_plan_ids
            ):
                raise ValueError("rate_plan_ids must contain positive integers.")
        if any(value is not None for value in (room_type_id, check_in, check_out, residency)):
            if (
                room_type_id is None
                or check_in is None
                or check_out is None
                or residency not in {"local", "foreign"}
            ):
                raise ValueError("room_type_id, check_in, check_out, and residency must be supplied together.")
            if hotel_id is None:
                raise ValueError("hotel_id is required for date-specific meal-plan availability.")
            validate_positive_int(room_type_id, "room_type_id")
            start, end = validate_stay_dates(check_in, check_out)
            rate_rows = _rows(await client.get_hotel_rateplans_availability(
                hotel_id, check_in, check_out
            ))
            coverage = rate_plan_coverage(rate_rows, room_type_id, start, end)
            eligible_rate_ids = {
                _rate_id(row)
                for row in coverage["plans"]
                if rate_plan_matches_residency(
                    row.get("title") or row.get("ratePlan") or row.get("ratePlanName") or row.get("name"),
                    residency,
                )
                and _rate_id(row) is not None
            }
            if rate_plan_ids is not None:
                eligible_rate_ids.intersection_update(rate_plan_ids)
            date_meal_ids = {
                meal_id
                for row in coverage["plans"]
                if _rate_id(row) in eligible_rate_ids
                and (meal_id := _meal_id(row)) is not None
            }
            rate_plan_ids = sorted(eligible_rate_ids)
        raw_plans = await fetch_hotel_meal_plans(hotel_id, pms=client)
        if date_meal_ids is not None:
            allowed_meal_ids = date_meal_ids
        elif hotel_id is None:
            allowed_meal_ids: set[int] = set()
        else:
            associations = await fetch_hotel_rate_plans(hotel_id, pms=client)
            allowed_meal_ids = {
                meal_id
                for row in associations
                if rate_plan_ids is None or _rate_id(row) in set(rate_plan_ids)
                for meal_id in [_meal_id(row)]
                if meal_id is not None
            }
        if rate_plan_ids is not None:
            raw_plans = [row for row in raw_plans if _meal_id(row) in allowed_meal_ids]
        plans = [_validate_meal_plan_record(row) for row in raw_plans]
        return {
            "success": True,
            "count": len(plans),
            "meal_plans": plans,
            "rate_plan_ids": rate_plan_ids or [],
        }
    except (ValueError, PmsError, PMSMealPlanError) as exc:
        return {"success": False, "error": str(exc), "meal_plans": []}


async def select_hotel_meal_plan(
    meal_plan_id: int,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(meal_plan_id, "meal_plan_id")
        detail = await fetch_meal_plan_detail(meal_plan_id, pms=pms)
        selected = _validate_meal_plan_record(detail)
        return {
            "success": True,
            "selected": selected,
            "confirmed_in_booking": False,
        }
    except (ValueError, PmsError, PMSMealPlanError) as exc:
        return {"success": False, "selected": None, "error": str(exc)}


async def remove_hotel_meal_plan(meal_plan_id: int) -> dict[str, Any]:
    try:
        validate_positive_int(meal_plan_id, "meal_plan_id")
        return {
            "success": True,
            "removed_meal_plan_id": meal_plan_id,
            "removed": True,
            "confirmed_in_booking": False,
        }
    except ValueError as exc:
        return {"success": False, "removed": None, "error": str(exc)}


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    offered_ids: set[int] = set()

    async def offer(
        rate_plan_ids: list[int] | None = None,
        room_type_id: int | None = None,
        check_in: str | None = None,
        check_out: str | None = None,
        residency: str | None = None,
    ) -> dict[str, Any]:
        result = await offer_hotel_meal_plans(
            rate_plan_ids=rate_plan_ids,
            hotel_id=ctx.hotel_id,
            room_type_id=room_type_id,
            check_in=check_in,
            check_out=check_out,
            residency=residency,
            pms=ctx.pms,
        )
        if not result["success"]:
            return error_envelope("meal_plans_unavailable", result["error"])
        offered_ids.clear()
        offered_ids.update(plan["meal_plan_id"] for plan in result["meal_plans"])
        return success_envelope(
            result,
            state_writes={
                "offered_meal_plan_ids": [
                    plan["meal_plan_id"] for plan in result["meal_plans"]
                ]
            },
        )

    async def select(meal_plan_id: int) -> dict[str, Any]:
        valid_offer_ids = set(offered_ids)
        if not valid_offer_ids:
            try:
                state = await default_state_service.get_state(ctx.session_id, hotel_id=ctx.hotel_id)
                valid_offer_ids = {
                    value for value in (getattr(getattr(state, "shared", None), "offered_meal_plan_ids", []) or [])
                    if isinstance(value, int) and not isinstance(value, bool) and value > 0
                }
            except Exception:
                valid_offer_ids = set()
        if valid_offer_ids and meal_plan_id not in valid_offer_ids:
            return error_envelope(
                "meal_plan_not_available",
                "Meal plan is not in the currently offered list.",
                kind="validation",
            )
        result = await select_hotel_meal_plan(meal_plan_id, pms=ctx.pms)
        if not result["success"]:
            return error_envelope("meal_plan_not_available", result["error"], kind="validation")
        return success_envelope(
            result,
            state_writes={"meal_plan_id": meal_plan_id, "meal_plan": result["selected"]["name"]},
        )

    async def remove(meal_plan_id: int) -> dict[str, Any]:
        result = await remove_hotel_meal_plan(meal_plan_id)
        if not result["success"]:
            return error_envelope("invalid_meal_plan_id", result["error"], kind="validation")
        return success_envelope(result, state_writes={"meal_plan_id": None, "meal_plan": None})

    return [
        ToolDefinition(
            name="offer_meal_plans",
            description="Lists meal plans associated with valid room and stay rate rows. Inputs: room_type_id, check_in/check_out, residency (local/foreign), and optional rate_plan_ids. Output: eligible plans and inclusions from the PMS.",
            fn=offer,
        ),
        ToolDefinition(
            name="select_meal_plan",
            description="Validates a guest meal-plan choice against PMS data. Inputs: meal_plan_id (positive integer). Output: selected meal-plan details, not a booking confirmation.",
            fn=select,
        ),
        ToolDefinition(
            name="remove_meal_plan",
            description="Removes the unconfirmed meal-plan choice. Inputs: meal_plan_id (positive integer). Output: removal status.",
            fn=remove,
        ),
    ]
