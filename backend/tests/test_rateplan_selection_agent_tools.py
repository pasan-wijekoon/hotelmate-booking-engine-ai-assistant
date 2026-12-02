"""Rate-plan validation and calculation tools bound to the active hotel session."""

import logging
from datetime import date, timedelta
from typing import Any

import pytest

from backend.service.pms_client import PmsClient, default_pms_client, PmsError, PmsHttpError
from backend.tools.default_agent_tools import ratePlan_Selection_agent_tools as rate_plan_tools
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    parse_iso_date,
    success_envelope,
    validate_positive_int,
    validate_stay_dates,
)

logger = logging.getLogger(__name__)


def _rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("items", "data", "result", "results", "value", "$values"):
            if isinstance(payload.get(key), list):
                return [row for row in payload[key] if isinstance(row, dict)]
        return [payload]
    return []


async def _get_pms_json(
    path: str,
    params: dict[str, Any] | None = None,
    pms: PmsClient | None = None,
) -> Any:
    return await (pms or default_pms_client).get_json(path, params=params)


def _rate_id(row: dict[str, Any]) -> int | None:
    value = row.get("hotelRatePlanID", row.get("ratePlanID", row.get("ratePlanId")))
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _valid_id(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _room_ids(row: dict[str, Any]) -> set[int]:
    """Every room identifier a PMS row carries (hotel room type and base room type)."""
    ids = {
        _valid_id(row.get(key))
        for key in ("hotelRoomTypeID", "hotelRoomTypeId", "roomTypeID", "roomTypeId")
    }
    return {value for value in ids if value is not None}


def _room_id(row: dict[str, Any]) -> int | None:
    # Same precedence as availability_check_agent_tools._room_id.
    for key in ("hotelRoomTypeID", "hotelRoomTypeId", "roomTypeID", "roomTypeId"):
        value = _valid_id(row.get(key))
        if value is not None:
            return value
    return None


async def fetch_hotel_rate_plans(
    hotel_id: int,
    pms: PmsClient | None = None,
) -> list[dict[str, Any]]:
    validate_positive_int(hotel_id, "hotel_id")
    return _rows(await _get_pms_json(f"/api/hotelrateplans/hotel/{hotel_id}", pms=pms))


async def fetch_rate_plan_availability(
    hotel_id: int,
    start_date: str,
    end_date: str,
    rate_code_id: int | None = None,
    currency_code: str | None = None,
    pms: PmsClient | None = None,
) -> list[dict[str, Any]]:
    validate_positive_int(hotel_id, "hotel_id")
    start, end = validate_stay_dates(start_date, end_date)
    params: dict[str, Any] = {
        "startDate": f"{start.isoformat()}T00:00:00",
        "endDate": f"{end.isoformat()}T00:00:00",
    }
    if rate_code_id is not None:
        params["rateCodeId"] = validate_positive_int(rate_code_id, "rate_code_id")
    if currency_code:
        params["currencyCode"] = currency_code.strip().upper()
    return _rows(await _get_pms_json(
        f"/api/hotelrateplans/availability/{hotel_id}",
        params=params,
        pms=pms,
    ))


async def offer_hotel_rate_plans(
    hotel_id: int,
    room_type_id: int | None = None,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        rows = await fetch_hotel_rate_plans(hotel_id, pms=pms)
        if room_type_id is not None:
            validate_positive_int(room_type_id, "room_type_id")
            rows = [row for row in rows if room_type_id in _room_ids(row)]
        plans = []
        for row in rows:
            rate_id = _rate_id(row)
            room_id = room_type_id if room_type_id is not None else _room_id(row)
            if rate_id is None:
                continue
            plans.append({
                "rate_plan_id": rate_id,
                "room_type_id": room_id,
                "name": row.get("ratePlan") or row.get("ratePlanName") or row.get("name"),
                "rate_code": row.get("rateCode") or row.get("code"),
                "default_rate": row.get("defaultRate"),
                "currency_code": row.get("currencyCode"),
                "meal_plan_id": row.get("mealPlanID", row.get("mealPlanId")),
                "cancellation_policy": row.get("cancellationPolicy"),
            })
        return {"success": True, "count": len(plans), "rate_plans": plans}
    except (ValueError, PmsError) as exc:
        return {"success": False, "error": str(exc), "rate_plans": []}


def _night(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return parse_iso_date(value[:10], "rate_date")
    except ValueError:
        return None


async def check_hotel_rate_plan_availability(
    hotel_id: int,
    start_date: str,
    end_date: str,
    room_type_id: int,
    adults: int,
    children: int = 0,
    rate_plan_id: int | None = None,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        start, end = validate_stay_dates(start_date, end_date)
        validate_positive_int(room_type_id, "room_type_id")
        validate_positive_int(adults, "adults")
        if isinstance(children, bool) or not isinstance(children, int) or children < 0:
            raise ValueError("children must be a non-negative integer.")
        if rate_plan_id is not None:
            validate_positive_int(rate_plan_id, "rate_plan_id")
        rows = await fetch_rate_plan_availability(
            hotel_id, start_date, end_date, pms=pms
        )
        nights = []
        cursor = start
        while cursor < end:
            nights.append(cursor)
            cursor += timedelta(days=1)
        if not rows:
            return {
                "success": True,
                "available": False,
                "reason": "no_rate_plan_covers_entire_stay",
                "missing_dates": [night.isoformat() for night in nights],
                "rate_plan_ids": [],
                "rate_plans": [],
                "stay": {"nights": len(nights)},
            }

        valid_rows = []
        malformed_room = False
        for row in rows:
            if not _room_ids(row):
                malformed_room = True
                continue
            if room_type_id not in _room_ids(row):
                continue
            if rate_plan_id is not None and _rate_id(row) != rate_plan_id:
                continue
            valid_rows.append(row)
        if malformed_room and not valid_rows:
            raise ValueError("PMS rate-plan rows must include a room type ID.")

        dated: dict[int, set[date]] = {}
        undated: dict[int, dict[str, Any]] = {}
        for row in valid_rows:
            plan_id = _rate_id(row)
            if plan_id is None:
                continue
            rate_date = _night(row.get("rateDate") or row.get("date") or row.get("startDate"))
            if rate_date is None:
                undated[plan_id] = row
            else:
                dated.setdefault(plan_id, set()).add(rate_date)
        expected = set(nights)
        complete = set()
        for plan_id, covered in dated.items():
            if expected.issubset(covered):
                complete.add(plan_id)
        if not dated:
            complete.update(undated)
        missing_dates = []
        if dated and not complete:
            union = set().union(*dated.values()) if dated else set()
            missing_dates = [night.isoformat() for night in nights if night not in union]
        plan_rows = [row for row in valid_rows if _rate_id(row) in complete]
        return {
            "success": True,
            "available": bool(complete),
            "reason": None if complete else "no_rate_plan_covers_entire_stay",
            "missing_dates": missing_dates,
            "rate_plan_ids": sorted(complete),
            "rate_plans": [
                {
                    "rate_plan_id": _rate_id(row),
                    "room_type_id": room_type_id,
                    "date": row.get("rateDate") or row.get("date"),
                    "rate": row.get("defaultRate", row.get("rate")),
                    "currency_code": row.get("currencyCode"),
                }
                for row in plan_rows
            ],
            "stay": {"nights": len(nights)},
        }
    except (ValueError, PmsError) as exc:
        return {
            "success": False,
            "available": False,
            "error": str(exc),
            "kind": "validation" if isinstance(exc, ValueError) else "transient",
            "retryable": isinstance(exc, PmsError),
        }


async def calculate_hotel_rate(
    hotel_id: int,
    rate_plan_id: int,
    start_date: str,
    end_date: str,
    room_type_id: int | None = None,
    pax_count: int = 1,
    currency_code: str | None = None,
    meal_plan_id: int | None = None,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        validate_positive_int(rate_plan_id, "rate_plan_id")
        start = parse_iso_date(start_date, "start_date")
        end = parse_iso_date(end_date, "end_date")
        if end <= start:
            raise ValueError("end_date must be after start_date.")
        validate_positive_int(room_type_id, "room_type_id")
        validate_positive_int(pax_count, "pax_count")
        if meal_plan_id is not None:
            validate_positive_int(meal_plan_id, "meal_plan_id")
        params: dict[str, Any] = {
            "hotelId": hotel_id,
            "ratePlanId": rate_plan_id,
            "roomTypeId": room_type_id,
            "startDate": f"{start.isoformat()}T00:00:00",
            "endDate": f"{end.isoformat()}T00:00:00",
            "paxCount": pax_count,
        }
        if currency_code:
            params["currencyCode"] = currency_code.strip().upper()
        if meal_plan_id is not None:
            params["mealPlanId"] = meal_plan_id
        raw = await _get_pms_json("/api/hotelrateplans/calculate-rate", params=params, pms=pms)
        if not isinstance(raw, dict):
            raise PmsError("PMS returned a malformed rate calculation.", "pms_bad_payload")
        daily = raw.get("dailyRates") or []
        calculation = {
            "rate_plan_id": raw.get("ratePlanId", rate_plan_id),
            "room_type_id": raw.get("roomTypeId", room_type_id),
            "meal_plan_id": raw.get("mealPlanId", meal_plan_id),
            "currency_code": raw.get("currencyCode", currency_code),
            "total_rate": raw.get("totalRate"),
            "average_rate": raw.get("averageRate"),
            "daily_rates": [
                {"date": item.get("date"), "rate": item.get("rate")}
                for item in daily if isinstance(item, dict)
            ],
            "nights": raw.get("totalDays"),
        }
        return {"success": True, "calculation": calculation}
    except (ValueError, PmsError) as exc:
        return {"success": False, "error": str(exc), "calculation": None}


async def select_hotel_rate_plan(
    hotel_id: int,
    rate_plan_id: int,
    room_type_id: int | None = None,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        validate_positive_int(rate_plan_id, "rate_plan_id")
        rows = await fetch_hotel_rate_plans(hotel_id, pms=pms)
        match = next(
            (
                row for row in rows
                if _rate_id(row) == rate_plan_id
                and (room_type_id is None or room_type_id in _room_ids(row))
            ),
            None,
        )
        if match is None:
            return {"success": False, "selected": None, "error": "Rate plan is not available for this hotel and room."}
        return {
            "success": True,
            "selected": {
                "rate_plan_id": rate_plan_id,
                "room_type_id": room_type_id if room_type_id is not None else _room_id(match),
                "name": match.get("ratePlan") or match.get("ratePlanName"),
                "residency": match.get("residency"),
                "country": match.get("country"),
            },
            "confirmed_in_booking": False,
        }
    except (ValueError, PmsError) as exc:
        return {"success": False, "selected": None, "error": str(exc)}


async def remove_hotel_rate_plan(rate_plan_id: int) -> dict[str, Any]:
    try:
        validate_positive_int(rate_plan_id, "rate_plan_id")
        return {
            "success": True,
            "removed_rate_plan_id": rate_plan_id,
            "removed": True,
            "confirmed_in_booking": False,
        }
    except ValueError as exc:
        return {"success": False, "removed": None, "error": str(exc)}


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    async def offer(room_type_id: int, check_in: str, check_out: str) -> dict[str, Any]:
        try:
            validate_stay_dates(check_in, check_out)
            rows = await fetch_rate_plan_availability(
                ctx.hotel_id, check_in, check_out, pms=ctx.pms
            )
            plans = await offer_hotel_rate_plans(ctx.hotel_id, room_type_id, pms=ctx.pms)
            if not plans["success"]:
                return error_envelope("rate_plans_unavailable", plans["error"])
            allowed = {
                plan["rate_plan_id"] for plan in plans["rate_plans"]
                if plan.get("room_type_id") in (None, room_type_id)
            }
            plan_ids = sorted({_rate_id(row) for row in rows if _rate_id(row) in allowed})
            if not plan_ids:
                logger.warning(
                    "offer_rate_plans empty room_type_id=%s availability_rows=%d hotel_plans=%d "
                    "availability_keys=%s plan_keys=%s allowed=%s",
                    room_type_id, len(rows), len(plans["rate_plans"]),
                    sorted(rows[0].keys()) if rows else [],
                    sorted(plans["rate_plans"][0].keys()) if plans["rate_plans"] else [],
                    sorted(allowed),
                )
            return success_envelope({
                "room_type_id": room_type_id,
                "check_in": check_in,
                "check_out": check_out,
                "rate_plan_ids": plan_ids,
                "rate_plans": [p for p in plans["rate_plans"] if p["rate_plan_id"] in plan_ids],
            })
        except (ValueError, PmsError) as exc:
            return error_envelope("rate_plans_unavailable", str(exc), kind="transient" if isinstance(exc, PmsError) else "validation", retryable=isinstance(exc, PmsError))

    async def check_coverage(
        room_type_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        rate_plan_id: int | None = None,
    ) -> dict[str, Any]:
        result = await check_hotel_rate_plan_availability(
            ctx.hotel_id, check_in, check_out, room_type_id, adults,
            children, rate_plan_id, pms=ctx.pms,
        )
        if not result["success"]:
            return error_envelope("rate_plan_validation_failed", result["error"], kind=result.get("kind"), retryable=result.get("retryable", False))
        return success_envelope(result)

    async def calculate(
        rate_plan_id: int,
        room_type_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        currency_code: str | None = None,
        meal_plan_id: int | None = None,
    ) -> dict[str, Any]:
        try:
            validate_positive_int(adults, "adults")
        except ValueError as exc:
            return error_envelope("invalid_occupancy", str(exc), kind="validation")
        result = await calculate_hotel_rate(
            ctx.hotel_id, rate_plan_id, check_in, check_out, room_type_id,
            adults, currency_code, meal_plan_id, pms=ctx.pms,
        )
        if not result["success"]:
            return error_envelope("rate_calculation_failed", result["error"], kind="validation")
        return success_envelope(result["calculation"])

    async def select(rate_plan_id: int, room_type_id: int | None = None) -> dict[str, Any]:
        result = await select_hotel_rate_plan(ctx.hotel_id, rate_plan_id, room_type_id, pms=ctx.pms)
        if not result["success"]:
            return error_envelope("rate_plan_not_available", result["error"], kind="validation")
        return success_envelope(
            result,
            state_writes={"rate_plan_id": rate_plan_id},
        )

    async def remove(rate_plan_id: int) -> dict[str, Any]:
        result = remove_hotel_rate_plan(rate_plan_id)
        return success_envelope(result) if result["success"] else error_envelope("invalid_rate_plan_id", result["error"], kind="validation")

    return [
        ToolDefinition(
            name="offer_rate_plans",
            description="Returns PMS rate plans for a room and stay. Inputs: room_type_id (int), check_in/check_out (date). Output: verified rate-plan options covering the stay.",
            fn=offer,
        ),
        ToolDefinition(
            name="check_rate_plan_availability",
            description="Checks full-stay rate-plan coverage. Inputs: room_type_id (int), check_in/check_out (date), adults (int), children (optional int), rate_plan_id (optional int). Output: coverage for each night or missing dates.",
            fn=check_coverage,
        ),
        ToolDefinition(
            name="calculate_rate",
            description="Calculates a live PMS rate. Inputs: rate_plan_id, room_type_id, check_in/check_out, adults, currency_code, meal_plan_id. Output: verified nightly rates and total.",
            fn=calculate,
        ),
        ToolDefinition(
            name="select_rate_plan",
            description="Validates a guest rate-plan selection against current PMS plans. Inputs: rate_plan_id (int), room_type_id (optional int). Output: verified selection, not a booking confirmation.",
            fn=select,
        ),
        ToolDefinition(
            name="remove_rate_plan",
            description="Removes an unconfirmed rate-plan choice. Inputs: rate_plan_id (int). Output: removal status.",
            fn=remove,
        ),
    ]


@pytest.mark.asyncio
async def test_calculate_hotel_rate_falls_back_to_verified_nightly_availability():
    class CalculatePms(PmsClient):
        def __init__(self):
            super().__init__(base_url="https://pms.test", access_token="test")

        async def get_json(self, path, params=None):
            captured_params.update(params or {})
            raise PmsHttpError(404)

        async def get_hotel_rateplans_availability(
            self, hotel_id, start_date, end_date, **kwargs
        ):
            return [
                {
                    "hotelRatePlanID": 170,
                    "roomTypeId": 6,
                    "mealPlanId": 1,
                    "rateDate": date.isoformat(),
                    "pax2": 122.0,
                }
                for date in (
                    __import__("datetime").date(2026, 12, 12),
                    __import__("datetime").date(2026, 12, 13),
                    __import__("datetime").date(2026, 12, 14),
                    __import__("datetime").date(2026, 12, 15),
                )
            ]

    captured_params: dict[str, Any] = {}
    result = await rate_plan_tools.calculate_hotel_rate(
        1,
        170,
        "2026-12-12",
        "2026-12-16",
        room_type_id=6,
        pax_count=2,
        currency_code="LKR",
        meal_plan_id=1,
        pms=CalculatePms(),
    )

    assert result["success"] is True
    assert result["calculation"]["total_rate"] == 488.0
    assert result["calculation"]["nights"] == 4
    assert captured_params["paxCount"] == 2