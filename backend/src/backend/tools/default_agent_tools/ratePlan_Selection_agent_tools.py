from datetime import date, datetime
from typing import Any

import httpx

from backend.config import PMS_ACCESS_TOKEN, PMS_API_BASE_URL


class PMSRatePlanError(RuntimeError):
    pass


def _validate_positive_id(value: int, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer.")


def _parse_iso_date(value: str, field_name: str) -> date:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required.")
    raw = value.strip()
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
        except ValueError as exc:
            raise ValueError(
                f"{field_name} must be an ISO date (YYYY-MM-DD)."
            ) from exc


def _validate_optional_positive_id(value: int | None, field_name: str) -> None:
    if value is not None:
        _validate_positive_id(value, field_name)


def _rate_plan_headers() -> dict[str, str]:
    if not PMS_API_BASE_URL:
        raise PMSRatePlanError("HotelMate PMS base URL is not configured.")
    if not PMS_ACCESS_TOKEN:
        raise PMSRatePlanError("HotelMate PMS access token is not configured.")
    return {
        "Accept": "application/json",
        "Authorization": f"Bearer {PMS_ACCESS_TOKEN}",
    }


def _public_rate_plan(rate_plan: dict[str, Any]) -> dict[str, Any]:
    public = {
        "rate_plan_id": rate_plan.get("hotelRatePlanID")
        or rate_plan.get("ratePlanID")
        or rate_plan.get("rateCodeId"),
        "record_id": rate_plan.get("recordID"),
        "rate_date": rate_plan.get("rateDate"),
        "default_rate": rate_plan.get("defaultRate"),
        "pax1": rate_plan.get("pax1"),
        "pax2": rate_plan.get("pax2"),
        "pax3": rate_plan.get("pax3"),
        "pax4": rate_plan.get("pax4"),
        "pax5": rate_plan.get("pax5"),
        "pax6": rate_plan.get("pax6"),
        "pax7": rate_plan.get("pax7"),
        "pax8": rate_plan.get("pax8"),
        "pax9": rate_plan.get("pax9"),
        "pax10": rate_plan.get("pax10"),
        "pax11": rate_plan.get("pax11"),
        "pax12": rate_plan.get("pax12"),
        "pax13": rate_plan.get("pax13"),
        "pax14": rate_plan.get("pax14"),
        "pax15": rate_plan.get("pax15"),
        "pax16": rate_plan.get("pax16"),
        "child_rate": rate_plan.get("child"),
        "date_from": rate_plan.get("dateFrom"),
        "date_to": rate_plan.get("dateTo"),
        "sell_mode": rate_plan.get("sellMode"),
        "rate_mode": rate_plan.get("rateMode"),
        "room_type_id": rate_plan.get("roomTypeID"),
        "primary_occupancy": rate_plan.get("primaryOccupancy"),
        "increase_by": rate_plan.get("increaseBy"),
        "decrease_by": rate_plan.get("decreaseBy"),
    }
    for key in (
        "name",
        "title",
        "description",
        "currencyCode",
        "currency_code",
        "rateCode",
        "rateCodeId",
    ):
        if key in rate_plan:
            public_key = {
                "currencyCode": "currency_code",
                "currency_code": "currency_code",
                "rateCode": "rate_code",
                "rateCodeId": "rate_code_id",
            }.get(key, key)
            public[public_key] = rate_plan[key]
    return public


async def _get_pms_json(
    path: str,
    *,
    params: dict[str, Any] | None = None,
    operation: str,
) -> dict[str, Any] | list[Any]:
    headers = _rate_plan_headers()
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{PMS_API_BASE_URL}{path}",
                params=params,
                headers=headers,
            )
    except httpx.RequestError as exc:
        raise PMSRatePlanError("Unable to connect to the HotelMate PMS.") from exc

    if not response.is_success:
        raise PMSRatePlanError(
            f"HotelMate PMS rate-plan {operation} failed with HTTP "
            f"{response.status_code}."
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise PMSRatePlanError(
            "HotelMate PMS returned invalid rate-plan JSON."
        ) from exc
    if not isinstance(payload, (dict, list)):
        raise PMSRatePlanError(
            "HotelMate PMS returned an invalid rate-plan response."
        )
    return payload


async def fetch_hotel_rate_plans(
    hotel_id: int,
    is_cm_active: bool | None = None,
) -> list[dict[str, Any]]:
    """Fetch rate plans for one hotel from the PMS."""
    _validate_positive_id(hotel_id, "hotel_id")
    if is_cm_active is not None and not isinstance(is_cm_active, bool):
        raise ValueError("is_cm_active must be a boolean.")

    params: dict[str, Any] = {}
    if is_cm_active is not None:
        params["isCmActive"] = is_cm_active
    payload = await _get_pms_json(
        f"/api/hotelrateplans/hotel/{hotel_id}",
        params=params,
        operation="listing",
    )

    if isinstance(payload, dict):
        payload = payload.get("items") or payload.get("data") or []
    if not isinstance(payload, list):
        raise PMSRatePlanError("HotelMate PMS returned an invalid rate-plan list.")

    plans: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            raise PMSRatePlanError("HotelMate PMS returned a malformed rate plan.")
        rate_plan_id = (
            item.get("hotelRatePlanID")
            or item.get("ratePlanID")
            or item.get("rateCodeId")
        )
        if (
            isinstance(rate_plan_id, bool)
            or not isinstance(rate_plan_id, int)
            or rate_plan_id <= 0
        ):
            raise PMSRatePlanError(
                "HotelMate PMS returned a rate plan without a valid ID."
            )
        plans.append(item)
    return plans


async def fetch_rate_plan_availability(
    hotel_id: int,
    start_date: str | None = None,
    end_date: str | None = None,
    rate_code_id: int | None = None,
    search: str | None = None,
    currency_code: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch PMS rate availability for a hotel and optional stay filters."""
    _validate_positive_id(hotel_id, "hotel_id")
    _validate_optional_positive_id(rate_code_id, "rate_code_id")
    if start_date is not None:
        _parse_iso_date(start_date, "start_date")
    if end_date is not None:
        _parse_iso_date(end_date, "end_date")
    if start_date is not None and end_date is not None:
        start = _parse_iso_date(start_date, "start_date")
        end = _parse_iso_date(end_date, "end_date")
        if end <= start:
            raise ValueError("end_date must be after start_date.")

    params: dict[str, Any] = {}
    if start_date is not None:
        params["startDate"] = _parse_iso_date(start_date, "start_date").isoformat()
    if end_date is not None:
        params["endDate"] = _parse_iso_date(end_date, "end_date").isoformat()
    if rate_code_id is not None:
        params["rateCodeId"] = rate_code_id
    if search is not None:
        params["search"] = search
    if currency_code is not None:
        params["currencyCode"] = currency_code

    payload = await _get_pms_json(
        f"/api/hotelrateplans/availability/{hotel_id}",
        params=params,
        operation="availability lookup",
    )
    if isinstance(payload, dict):
        payload = payload.get("items") or payload.get("data") or []
    if not isinstance(payload, list):
        raise PMSRatePlanError(
            "HotelMate PMS returned an invalid rate-plan availability list."
        )
    if not all(isinstance(item, dict) for item in payload):
        raise PMSRatePlanError(
            "HotelMate PMS returned malformed rate-plan availability data."
        )
    return payload


async def calculate_hotel_rate(
    hotel_id: int,
    rate_plan_id: int,
    currency_code: str | None = None,
    meal_plan_id: int | None = None,
    room_type_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    pax_count: int | None = None,
) -> dict[str, Any]:
    """Calculate a PMS rate before the guest confirms a selection."""
    try:
        _validate_positive_id(hotel_id, "hotel_id")
        _validate_positive_id(rate_plan_id, "rate_plan_id")
        _validate_optional_positive_id(meal_plan_id, "meal_plan_id")
        _validate_optional_positive_id(room_type_id, "room_type_id")
        if pax_count is not None:
            _validate_positive_id(pax_count, "pax_count")
        if (start_date is None) != (end_date is None):
            raise ValueError("start_date and end_date must be provided together.")
        if start_date is not None and end_date is not None:
            start = _parse_iso_date(start_date, "start_date")
            end = _parse_iso_date(end_date, "end_date")
            if end <= start:
                raise ValueError("end_date must be after start_date.")
    except ValueError as exc:
        return {"success": False, "error": str(exc), "calculation": None}

    params: dict[str, Any] = {
        "hotelId": hotel_id,
        "ratePlanId": rate_plan_id,
    }
    if currency_code is not None:
        params["currencyCode"] = currency_code
    if meal_plan_id is not None:
        params["mealPlanId"] = meal_plan_id
    if room_type_id is not None:
        params["roomTypeId"] = room_type_id
    if start_date is not None:
        params["startDate"] = _parse_iso_date(start_date, "start_date").isoformat()
    if end_date is not None:
        params["endDate"] = _parse_iso_date(end_date, "end_date").isoformat()
    if pax_count is not None:
        params["paxCount"] = pax_count

    try:
        payload = await _get_pms_json(
            "/api/hotelrateplans/calculate-rate",
            params=params,
            operation="calculation",
        )
    except (PMSRatePlanError, ValueError) as exc:
        return {"success": False, "error": str(exc), "calculation": None}

    if not isinstance(payload, dict):
        return {
            "success": False,
            "error": "HotelMate PMS returned an invalid rate calculation.",
            "calculation": None,
        }

    daily_rates = payload.get("dailyRates")
    if daily_rates is not None and not isinstance(daily_rates, list):
        daily_rates = None

    return {
        "success": True,
        "calculation": {
            "hotel_id": payload.get("hotelId", hotel_id),
            "rate_plan_id": payload.get("ratePlanId", rate_plan_id),
            "currency_code": payload.get("currencyCode", currency_code),
            "meal_plan_id": payload.get("mealPlanId", meal_plan_id),
            "room_type_id": payload.get("roomTypeId", room_type_id),
            "start_date": payload.get("startDate", start_date),
            "end_date": payload.get("endDate", end_date),
            "pax_count": payload.get("paxCount", pax_count),
            "total_days": payload.get("totalDays"),
            "total_rate": payload.get("totalRate"),
            "average_rate": payload.get("averageRate"),
            "child_rate": payload.get("childRate"),
            "daily_rates": daily_rates,
        },
    }


async def offer_hotel_rate_plans(
    hotel_id: int,
    is_cm_active: bool | None = None,
) -> dict[str, Any]:
    """List live PMS rate plans for the guest."""
    try:
        _validate_positive_id(hotel_id, "hotel_id")
        plans = await fetch_hotel_rate_plans(hotel_id, is_cm_active)
    except (PMSRatePlanError, ValueError) as exc:
        return {"success": False, "error": str(exc), "rate_plans": [], "count": 0}

    public_plans = [_public_rate_plan(item) for item in plans]
    return {
        "success": True,
        "rate_plans": public_plans,
        "count": len(public_plans),
    }


async def select_hotel_rate_plan(
    hotel_id: int,
    rate_plan_id: int,
) -> dict[str, Any]:
    """Validate a live PMS rate plan before booking."""
    try:
        _validate_positive_id(hotel_id, "hotel_id")
        _validate_positive_id(rate_plan_id, "rate_plan_id")
        plans = await fetch_hotel_rate_plans(hotel_id)
    except (PMSRatePlanError, ValueError) as exc:
        return {"success": False, "error": str(exc), "selected": None}

    selected = next(
        (
            item
            for item in plans
            if (
                item.get("hotelRatePlanID")
                or item.get("ratePlanID")
                or item.get("rateCodeId")
            )
            == rate_plan_id
        ),
        None,
    )
    if selected is None:
        return {
            "success": False,
            "error": "The rate plan is not available for this hotel.",
            "selected": None,
        }

    return {
        "success": True,
        "selected": _public_rate_plan(selected),
        "confirmed_in_booking": False,
    }


async def remove_hotel_rate_plan(
    rate_plan_id: int,
) -> dict[str, Any]:
    """Remove a rate-plan selection before the booking is confirmed."""
    try:
        _validate_positive_id(rate_plan_id, "rate_plan_id")
    except ValueError as exc:
        return {"success": False, "error": str(exc), "removed": None}
    return {
        "success": True,
        "removed_rate_plan_id": rate_plan_id,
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
    """Build context-bound rate plan tools."""
    hotel_id = ctx.hotel_id

    async def offer_rate_plans(is_cm_active: bool | None = None) -> dict[str, Any]:
        """Offer rate plans for the current hotel."""
        res = await offer_hotel_rate_plans(hotel_id=hotel_id, is_cm_active=is_cm_active)
        if res.get("success"):
            return success_envelope(data=res)
        return error_envelope("rate_plans_error", res.get("error", "Error"), meta=res)

    async def calculate_rate(
        rate_plan_id: int,
        currency_code: str | None = None,
        meal_plan_id: int | None = None,
        room_type_id: int | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        pax_count: int | None = None,
    ) -> dict[str, Any]:
        """Calculate rate totals for the current hotel."""
        res = await calculate_hotel_rate(
            hotel_id=hotel_id,
            rate_plan_id=rate_plan_id,
            currency_code=currency_code,
            meal_plan_id=meal_plan_id,
            room_type_id=room_type_id,
            start_date=start_date,
            end_date=end_date,
            pax_count=pax_count,
        )
        if res.get("success"):
            return success_envelope(data=res)
        return error_envelope("calculate_rate_error", res.get("error", "Error"), meta=res)

    async def select_rate_plan(rate_plan_id: int) -> dict[str, Any]:
        """Validate and select a rate plan for the booking."""
        res = await select_hotel_rate_plan(hotel_id=hotel_id, rate_plan_id=rate_plan_id)
        if res.get("success"):
            return success_envelope(data=res)
        return error_envelope("select_rate_plan_error", res.get("error", "Error"), meta=res)

    async def remove_rate_plan(rate_plan_id: int) -> dict[str, Any]:
        """Remove a selected rate plan."""
        res = await remove_hotel_rate_plan(rate_plan_id=rate_plan_id)
        if res.get("success"):
            return success_envelope(data=res)
        return error_envelope("remove_rate_plan_error", res.get("error", "Error"), meta=res)

    return [
        ToolDefinition(
            name="offer_rate_plans",
            description=(
                "Lists live rate plans for the hotel and room. "
                "Inputs: is_cm_active (optional bool). "
                "Output: rate_plans list with rate_plan_id, room_type_id, currency, and prices."
            ),
            fn=offer_rate_plans,
        ),
        ToolDefinition(
            name="calculate_rate",
            description=(
                "Calculates total and daily rates for a rate plan and stay dates. "
                "Inputs: rate_plan_id (int), start_date (ISO date), end_date (ISO date), currency_code (optional str), meal_plan_id (optional int), room_type_id (optional int), pax_count (optional int). "
                "Output: calculation summary with total_rate, average_rate, child_rate, and daily_rates."
            ),
            fn=calculate_rate,
        ),
        ToolDefinition(
            name="select_rate_plan",
            description=(
                "Validates and selects a rate plan before booking. "
                "Inputs: rate_plan_id (int). "
                "Output: selected rate plan details."
            ),
            fn=select_rate_plan,
        ),
        ToolDefinition(
            name="remove_rate_plan",
            description=(
                "Removes a rate-plan selection before confirmation. "
                "Inputs: rate_plan_id (int). "
                "Output: confirmation of removal."
            ),
            fn=remove_rate_plan,
        ),
    ]