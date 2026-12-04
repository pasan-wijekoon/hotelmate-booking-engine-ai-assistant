"""Rate-plan validation and calculation tools bound to the active hotel session."""

import logging
from datetime import date, timedelta
from typing import Any

from backend.service.pms_client import PmsClient, default_pms_client, PmsError, PmsHttpError
from backend.service.state_service import default_state_service
from backend.tools.default_agent_tools.availability_check_agent_tools import rate_plan_coverage
from backend.service.pricing import calculate_server_total
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    parse_iso_date,
    rate_plan_matches_residency,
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


def _title(row: dict[str, Any]) -> Any:
    return row.get("title") or row.get("ratePlan") or row.get("ratePlanName") or row.get("name")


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
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
    }
    if rate_code_id is not None:
        params["rateCodeId"] = validate_positive_int(rate_code_id, "rate_code_id")
    if currency_code:
        params["currencyCode"] = currency_code.strip().upper()
    client = pms or default_pms_client
    if hasattr(client, "get_hotel_rateplans_availability"):
        return _rows(await client.get_hotel_rateplans_availability(
            hotel_id,
            start.isoformat(),
            end.isoformat(),
            rate_code_id=validate_positive_int(rate_code_id, "rate_code_id") if rate_code_id is not None else None,
            currency_code=currency_code.strip().upper() if currency_code else None,
        ))
    return _rows(await _get_pms_json(
        f"/api/hotelrateplans/availability/{hotel_id}",
        params=params,
        pms=pms,
    ))


async def offer_hotel_rate_plans(
    hotel_id: int,
    room_type_id: int | None = None,
    pms: PmsClient | None = None,
    residency: str | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        rows = await fetch_hotel_rate_plans(hotel_id, pms=pms)
        if room_type_id is not None:
            validate_positive_int(room_type_id, "room_type_id")
            rows = [row for row in rows if room_type_id in _room_ids(row)]
        plans = []
        for row in rows:
            if residency is not None and not rate_plan_matches_residency(
                _title(row),
                residency,
            ):
                continue
            rate_id = _rate_id(row)
            room_id = room_type_id if room_type_id is not None else _room_id(row)
            if rate_id is None:
                continue
            plans.append({
                "rate_plan_id": rate_id,
                "room_type_id": room_id,
                "name": _title(row),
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
    residency: str | None = None,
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

        if residency is not None:
            rows = [
                row for row in rows
                if rate_plan_matches_residency(
                    _title(row),
                    residency,
                )
            ]
        coverage = rate_plan_coverage(rows, room_type_id, start, end, rate_plan_id)
        complete = set(coverage["plan_ids"])
        plan_rows = coverage["plans"]
        return {
            "success": True,
            "available": bool(complete),
            "reason": None if complete else "no_rate_plan_covers_entire_stay",
            "missing_dates": coverage["missing_dates"],
            "rate_plan_ids": sorted(complete),
            "rate_plans": [
                {
                    "rate_plan_id": _rate_id(row),
                    "room_type_id": room_type_id,
                    "date": row.get("dt") or row.get("rateDate") or row.get("date"),
                    "rate": row.get("defaultRate", row.get("rate")),
                    "currency_code": row.get("currencyCode"),
                }
                for row in plan_rows
            ],
            "stay": {"nights": coverage["nights"]},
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
    adults: int | None = None,
    children: int = 0,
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
            if isinstance(meal_plan_id, bool) or not isinstance(meal_plan_id, int) or meal_plan_id < 0:
                raise ValueError("meal_plan_id must be a non-negative integer.")
        normalized_meal_plan_id = meal_plan_id if meal_plan_id and meal_plan_id > 0 else None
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
        if normalized_meal_plan_id is not None:
            params["mealPlanId"] = normalized_meal_plan_id
        client = pms or default_pms_client
        try:
            raw = await client.get_json("/api/hotelrateplans/calculate-rate", params=params)
        except PmsHttpError as exc:
            if exc.status_code != 404:
                raise
            availability = await client.get_hotel_rateplans_availability(
                hotel_id,
                start.isoformat(),
                end.isoformat(),
                currency_code=currency_code,
            )
            nightly: list[dict[str, Any]] = []
            nights = []
            cursor = start
            while cursor < end:
                nights.append(cursor)
                cursor += timedelta(days=1)
            pax_key = f"pax{pax_count}"
            for night in nights:
                matches = [
                    row for row in _rows(availability)
                    if _valid_id(row.get("hotelRatePlanID"))
                    == rate_plan_id
                    and _valid_id(
                        row.get("hotelRoomTypeID")
                        or row.get("hotelRoomTypeId")
                        or row.get("roomTypeId")
                        or row.get("roomTypeID")
                    )
                    == room_type_id
                    and str(row.get("rateDate") or row.get("date") or "")[:10]
                    == night.isoformat()
                ]
                if normalized_meal_plan_id is not None:
                    matches = [
                        row for row in matches
                        if _valid_id(row.get("mealPlanId")) in (None, normalized_meal_plan_id)
                    ]
                if not matches:
                    raise PmsError(
                        "PMS rate calculation is unavailable and no verified nightly rate covers this stay.",
                        "pms_rate_unavailable",
                    )
                row = matches[0]
                rate_value = row.get(pax_key)
                if rate_value is None:
                    rate_value = row.get("defaultRate")
                try:
                    nightly_rate = float(rate_value)
                except (TypeError, ValueError):
                    raise PmsError(
                        "PMS returned an invalid nightly rate for the selected stay.",
                        "pms_bad_payload",
                    )
                nightly.append({"date": night.isoformat(), "rate": nightly_rate})
            raw = {
                "ratePlanId": rate_plan_id,
                "roomTypeId": room_type_id,
                "mealPlanId": normalized_meal_plan_id,
                "currencyCode": currency_code,
                "totalRate": sum(item["rate"] for item in nightly),
                "averageRate": sum(item["rate"] for item in nightly) / len(nightly),
                "dailyRates": [
                    {"date": item["date"], "rate": item["rate"]}
                    for item in nightly
                ],
                "totalDays": len(nightly),
                "_calculation_source": "verified_availability",
            }
        if not isinstance(raw, dict):
            raise PmsError("PMS returned a malformed rate calculation.", "pms_bad_payload")
        daily = raw.get("dailyRates") or []
        calculation = {
            "rate_plan_id": raw.get("ratePlanId", rate_plan_id),
            "room_type_id": raw.get("roomTypeId", room_type_id),
            "meal_plan_id": raw.get("mealPlanId", meal_plan_id),
            "currency_code": raw.get("currencyCode", currency_code),
            "total_rate": float(calculate_server_total(raw, children=children)),
            "average_rate": raw.get("averageRate"),
            "daily_rates": [
                {"date": item.get("date"), "rate": item.get("rate")}
                for item in daily if isinstance(item, dict)
            ],
            "nights": raw.get("totalDays"),
        }
        return {"success": True, "calculation": calculation}
    except (ValueError, PmsError) as exc:
        kind = "validation"
        if isinstance(exc, PmsHttpError) and exc.status_code not in (400, 422):
            kind = "transient" if exc.status_code >= 500 or exc.status_code in (429,) else "validation"
        elif isinstance(exc, PmsError) and not isinstance(exc, PmsHttpError):
            kind = "transient"
        return {
            "success": False,
            "error": str(exc),
            "calculation": None,
            "kind": kind,
            "retryable": kind == "transient",
        }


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
    offered_rate_plan_ids: set[int] = set()

    async def offer(
        room_type_id: int,
        check_in: str,
        check_out: str,
        residency: str | None = None,
    ) -> dict[str, Any]:
        try:
            if residency not in {"local", "foreign"}:
                return error_envelope(
                    "residency_required",
                    "A verified resident or non-resident classification is required.",
                    kind="validation",
                )
            start, end = validate_stay_dates(check_in, check_out)
            validate_positive_int(room_type_id, "room_type_id")
            rows = await fetch_rate_plan_availability(
                ctx.hotel_id, check_in, check_out, pms=ctx.pms
            )
            rows = [
                row for row in rows
                if rate_plan_matches_residency(
                    _title(row),
                    residency,
                )
            ]
            coverage = rate_plan_coverage(rows, room_type_id, start, end)
            plan_ids = coverage["plan_ids"]
            # Descriptive details come from the availability rows themselves, so the
            # result never depends on a second endpoint agreeing on the room.
            details: dict[int, dict[str, Any]] = {}
            for row in coverage["plans"]:
                rate_id = _rate_id(row)
                if rate_id is None or rate_id in details:
                    continue
                details[rate_id] = {
                    "rate_plan_id": rate_id,
                    "room_type_id": room_type_id,
                    "name": _title(row),
                    "rate_code": row.get("rateCode") or row.get("code"),
                    "default_rate": row.get("defaultRate"),
                    "currency_code": row.get("currencyCode"),
                    "meal_plan_id": row.get("mealPlanID", row.get("mealPlanId")),
                    "cancellation_policy": row.get("cancellationPolicy"),
                }
            if not plan_ids:
                logger.warning(
                    "offer_rate_plans empty room_type_id=%s availability_rows=%d row_keys=%s "
                    "room_ids_in_rows=%s missing_dates=%s",
                    room_type_id, len(rows),
                    sorted(rows[0].keys()) if rows else [],
                    sorted({str(r.get("roomTypeID", r.get("hotelRoomTypeID"))) for r in rows})[:15],
                    coverage["missing_dates"],
                )
            offered_rate_plan_ids.clear()
            offered_rate_plan_ids.update(plan_ids)
            return success_envelope({
                "room_type_id": room_type_id,
                "residency": residency,
                "check_in": check_in,
                "check_out": check_out,
                "available": bool(plan_ids),
                "rate_plan_ids": plan_ids,
                "rate_plans": [details[i] for i in plan_ids if i in details],
            }, state_writes={"offered_rate_plan_ids": plan_ids})
        except (ValueError, PmsError) as exc:
            return error_envelope("rate_plans_unavailable", str(exc), kind="transient" if isinstance(exc, PmsError) else "validation", retryable=isinstance(exc, PmsError))

    async def check_coverage(
        room_type_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        rate_plan_id: int | None = None,
        residency: str | None = None,
    ) -> dict[str, Any]:
        if residency not in {"local", "foreign"}:
            return error_envelope(
                "residency_required",
                "A verified resident or non-resident classification is required.",
                kind="validation",
            )
        result = await check_hotel_rate_plan_availability(
            ctx.hotel_id, check_in, check_out, room_type_id, adults,
            children, rate_plan_id, pms=ctx.pms, residency=residency,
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
        children: int = 0,
    ) -> dict[str, Any]:
        try:
            validate_positive_int(adults, "adults")
        except ValueError as exc:
            return error_envelope("invalid_occupancy", str(exc), kind="validation")
        result = await calculate_hotel_rate(
            ctx.hotel_id, rate_plan_id, check_in, check_out, room_type_id,
            adults + children, currency_code, meal_plan_id, pms=ctx.pms,
            adults=adults, children=children,
        )
        if not result["success"]:
            return error_envelope("rate_calculation_failed", result["error"], kind="validation")
        return success_envelope(result["calculation"])

    async def select(
        rate_plan_id: int,
        room_type_id: int | None = None,
        residency: str | None = None,
    ) -> dict[str, Any]:
        if residency not in {"local", "foreign"}:
            return error_envelope(
                "residency_required",
                "A verified resident or non-resident classification is required.",
                kind="validation",
            )
        valid_offer_ids = set(offered_rate_plan_ids)
        if not valid_offer_ids:
            try:
                state = await default_state_service.get_state(ctx.session_id, hotel_id=ctx.hotel_id)
                valid_offer_ids = {
                    value for value in (getattr(getattr(state, "shared", None), "offered_rate_plan_ids", []) or [])
                    if isinstance(value, int) and not isinstance(value, bool) and value > 0
                }
            except Exception:
                valid_offer_ids = set()
        if rate_plan_id not in valid_offer_ids:
            return error_envelope(
                "rate_plan_not_offered",
                "The rate plan must be selected from the current residency-matched IBE offers.",
                kind="validation",
            )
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
            description="Returns IBE PMS rate plans matching the guest's residency for a room and stay. Inputs: room_type_id (int), check_in/check_out (date), residency (local or foreign). Output: verified rate-plan options covering the stay.",
            fn=offer,
        ),
        ToolDefinition(
            name="check_rate_plan_availability",
            description="Checks full-stay coverage only for IBE plans matching residency. Inputs: room_type_id, check_in/check_out, adults, children, residency (local or foreign), and optional rate_plan_id. Output: coverage for each night or missing dates.",
            fn=check_coverage,
        ),
        ToolDefinition(
            name="calculate_rate",
            description="Calculates a live PMS rate. Inputs: rate_plan_id, room_type_id, check_in/check_out, adults, currency_code, meal_plan_id. Output: verified nightly rates and total.",
            fn=calculate,
        ),
        ToolDefinition(
            name="select_rate_plan",
            description="Validates a guest selection from the current residency-matched IBE plan offers. Inputs: rate_plan_id, residency (local or foreign), room_type_id (optional int). Output: verified selection, not a booking confirmation.",
            fn=select,
        ),
        ToolDefinition(
            name="remove_rate_plan",
            description="Removes an unconfirmed rate-plan choice. Inputs: rate_plan_id (int). Output: removal status.",
            fn=remove,
        ),
    ]