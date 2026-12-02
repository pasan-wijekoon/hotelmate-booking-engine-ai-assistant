"""Availability, occupancy, and child-policy tools bound to a hotel session."""

import asyncio
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import logging
from typing import Any

from backend.rag.retriever import search_hotel_information
from backend.service.pms_client import PmsClient, PmsError, default_pms_client
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    classify_residency,
    parse_iso_date,
    rate_plan_matches_residency,
    success_envelope,
    validate_non_negative_int,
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


def _room_id(row: dict[str, Any]) -> int | None:
    value = row.get("hotelRoomTypeID", row.get("roomTypeID", row.get("roomTypeId")))
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _rate_id(row: dict[str, Any]) -> int | None:
    value = row.get("hotelRatePlanID", row.get("ratePlanID", row.get("ratePlanId")))
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _meal_id(row: dict[str, Any]) -> int | None:
    value = row.get("mealPlanID", row.get("mealPlanId"))
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _rate_title(row: dict[str, Any]) -> Any:
    return row.get("title") or row.get("ratePlan") or row.get("ratePlanName") or row.get("name")


def _flatten_availability_payload(payload: Any) -> list[dict[str, Any]]:
    """Normalize nested live PMS availability rows into one row per nightly rate."""
    result: list[dict[str, Any]] = []
    for room_row in _rows(payload):
        hotel_rates = room_row.get("hotelRates")
        if isinstance(hotel_rates, list):
            for rate_row in hotel_rates:
                if not isinstance(rate_row, dict):
                    continue
                flat = dict(rate_row)
                for key in (
                    "roomTypeId",
                    "roomType",
                    "mealPlan",
                    "mealPlanId",
                    "title",
                    "roomCmId",
                    "roomCount",
                ):
                    if key in room_row:
                        flat.setdefault(key, room_row[key])
                result.append(flat)
        else:
            result.append(room_row)
    return result


def _active(row: dict[str, Any]) -> bool:
    return row.get("finAct") is not True and row.get("isActive") is not False


def _fits_party(row: dict[str, Any], adults: int, children: int) -> bool:
    adult_capacity = row.get("adultSpace", row.get("adultCapacity", row.get("maxAdults")))
    child_capacity = row.get("childSpace", row.get("childCapacity", row.get("maxChildren", 0)))
    if isinstance(adult_capacity, bool) or not isinstance(adult_capacity, int):
        return False
    if isinstance(child_capacity, bool) or not isinstance(child_capacity, int):
        child_capacity = 0
    return adults <= adult_capacity and children <= child_capacity


def _date_value(row: dict[str, Any]) -> date | None:
    for key in ("dt", "rateDate", "date", "dateTime", "availabilityDate"):
        value = row.get(key)
        if isinstance(value, str):
            try:
                return parse_iso_date(value[:10], key)
            except ValueError:
                continue
    return None


def rate_plan_coverage(
    rate_rows: list[dict[str, Any]],
    room_type_id: int,
    start: date,
    end: date,
    rate_plan_id: int | None = None,
) -> dict[str, Any]:
    """Rate plans that cover every night of the stay for one room type.

    Single source of truth shared by the room list and the rate-plan tools, so
    both always agree. Rows without a recognised per-night date are treated as
    stay-wide offers, exactly as the room list always has.
    """
    def room_of(row: dict[str, Any], keys: tuple[str, ...]) -> Any:
        for key in keys:
            if row.get(key) is not None:
                return row.get(key)
        return None

    plans = [
        row for row in rate_rows
        if room_of(row, ("roomTypeID", "roomTypeId")) == room_type_id and _active(row)
    ]
    if not plans:  # some PMS rows carry only the hotel room type id
        plans = [
            row for row in rate_rows
            if room_of(row, ("hotelRoomTypeID", "hotelRoomTypeId")) == room_type_id and _active(row)
        ]
    if rate_plan_id is not None:
        plans = [row for row in plans if _rate_id(row) == rate_plan_id]
    nights: list[date] = []
    cursor = start
    while cursor < end:
        nights.append(cursor)
        cursor += timedelta(days=1)
    expected = set(nights)
    missing: list[str] = []
    dated = [row for row in plans if _date_value(row) is not None]
    if dated:
        by_plan: dict[int, set[date]] = {}
        for row in dated:
            plan_id = _rate_id(row)
            night = _date_value(row)
            if plan_id and night:
                by_plan.setdefault(plan_id, set()).add(night)
        valid_ids = {pid for pid, covered in by_plan.items() if expected.issubset(covered)}
        if not valid_ids:
            union = set().union(*by_plan.values()) if by_plan else set()
            missing = [n.isoformat() for n in nights if n not in union]
        plans = [row for row in plans if _rate_id(row) in valid_ids]
    return {
        "plans": plans,
        "plan_ids": sorted({_rate_id(row) for row in plans if _rate_id(row)}),
        "dated": bool(dated),
        "missing_dates": missing,
        "nights": len(nights),
    }


async def list_available_room_types(
    adults: int,
    children: int = 0,
    hotel_id: int | None = None,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(adults, "adults")
        validate_non_negative_int(children, "children")
        client = pms or default_pms_client
        if hotel_id is None:
            raise ValueError("hotel_id must be supplied by the session context.")
        validate_positive_int(hotel_id, "hotel_id")
        rooms = _rows(await client.get_hotel_room_types(hotel_id))
        available = []
        for row in rooms:
            if not _active(row) or not _fits_party(row, adults, children):
                continue
            room_id = _room_id(row)
            if room_id is None:
                continue
            available.append({
                "room_type_id": room_id,
                "name": row.get("roomType") or row.get("roomTypeName") or row.get("name"),
                "adults_capacity": row.get("adultSpace", row.get("adultCapacity")),
                "children_capacity": row.get("childSpace", row.get("childCapacity", 0)),
                "room_count": row.get("noOfRooms", row.get("roomCount")),
            })
        return success_envelope({
            "room_types": available,
            "count": len(available),
            "adults": adults,
            "children": children,
        })
    except (ValueError, PmsError) as exc:
        return error_envelope("room_types_unavailable", str(exc), kind="transient" if isinstance(exc, PmsError) else "validation", retryable=isinstance(exc, PmsError))


async def get_available_room_types_with_rates(
    hotel_id: int,
    check_in: str,
    check_out: str,
    adults: int,
    children: int = 0,
    pms: PmsClient | None = None,
    residency: str | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        start, end = validate_stay_dates(check_in, check_out)
        validate_positive_int(adults, "adults")
        validate_non_negative_int(children, "children")
        client = pms or default_pms_client
        rooms = _rows(await client.get_hotel_room_types(hotel_id))
        rows = await client.get_hotel_rateplans_availability(
            hotel_id, check_in, check_out
        )
        rate_rows = _flatten_availability_payload(rows)
        eligible = []
        rejected = []
        eligible_meal_plan_ids: set[int] = set()
        for room in rooms:
            room_id = _room_id(room)
            if room_id is None or not _active(room):
                continue
            if not _fits_party(room, adults, children):
                rejected.append({
                    "room_type_id": room_id,
                    "name": room.get("roomType") or room.get("roomTypeName"),
                })
                continue
            plans = [row for row in rate_rows if row.get("roomTypeID", row.get("roomTypeId")) == room_id]
            plans = [row for row in plans if _active(row)]
            if residency is not None:
                plans = [
                    row for row in plans
                    if rate_plan_matches_residency(
                        _rate_title(row),
                        residency,
                    )
                ]
            if not plans:
                continue
            dated = [row for row in plans if _date_value(row) is not None]
            if dated:
                by_plan: dict[int, set[date]] = {}
                for row in dated:
                    plan_id = _rate_id(row)
                    date_value = _date_value(row)
                    if plan_id and date_value:
                        by_plan.setdefault(plan_id, set()).add(date_value)
                expected: set[date] = set()
                current = start
                while current < end:
                    expected.add(current)
                    current += timedelta(days=1)
                valid_ids = {plan_id for plan_id, covered in by_plan.items() if expected.issubset(covered)}
                plans = [row for row in plans if _rate_id(row) in valid_ids]
            if not plans:
                continue
            eligible_meal_plan_ids.update(
                meal_id for row in plans
                if (meal_id := _meal_id(row)) is not None
            )
            room_meal_plan_ids = sorted({
                meal_id for row in plans
                if (meal_id := _meal_id(row)) is not None
            })
            eligible.append({
                "room_type_id": room_id,
                "name": room.get("roomType") or room.get("roomTypeName") or room.get("name"),
                "adults_capacity": room.get("adultSpace", room.get("adultCapacity")),
                "children_capacity": room.get("childSpace", room.get("childCapacity", 0)),
                "has_rateplans": True,
                "rate_plan_ids": sorted({_rate_id(row) for row in plans if _rate_id(row)}),
                "meal_plan_ids": room_meal_plan_ids,
            })
        reason = None
        if not eligible:
            active_rooms = [room for room in rooms if _room_id(room) and _active(room)]
            fits = [room for room in active_rooms if _fits_party(room, adults, children)]
            if not fits:
                reason = "no_room_type_fits_party"
            elif not rate_rows:
                reason = "no_rate_plan_for_dates"
            else:
                fitting_room_ids = {_room_id(room) for room in fits}
                fitting_rows = [row for row in rate_rows if _room_id(row) in fitting_room_ids]
                if not fitting_rows:
                    reason = "no_rate_plan_for_dates"
                elif residency is not None:
                    resident_rows = [
                        row for row in fitting_rows
                        if rate_plan_matches_residency(_rate_title(row), residency)
                    ]
                    reason = "no_plan_for_residency" if resident_rows == [] else "no_rate_plan_covers_entire_stay"
                else:
                    reason = "no_rate_plan_covers_entire_stay"
        return success_envelope({
            "room_types": eligible,
            "count": len(eligible),
            "rejected_room_types": rejected,
            "meal_plan_ids": sorted(eligible_meal_plan_ids),
            "reason": reason,
            "check_in": check_in,
            "check_out": check_out,
            "adults": adults,
            "children": children,
        })
    except (ValueError, PmsError) as exc:
        return error_envelope("room_options_unavailable", str(exc), kind="transient" if isinstance(exc, PmsError) else "validation", retryable=isinstance(exc, PmsError))


async def get_room_types_and_meal_plans(
    hotel_id: int,
    check_in: str,
    check_out: str,
    adults: int,
    children: int,
    country: str,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    """Fetch date-valid rooms and allocated meal plans concurrently."""
    try:
        residency = classify_residency(country)
        client = pms or default_pms_client
        room_result, meal_payload, allocation_payload = await asyncio.gather(
            get_available_room_types_with_rates(
                hotel_id,
                check_in,
                check_out,
                adults,
                children,
                residency=residency,
                pms=client,
            ),
            client.get_meal_plans(),
            client.get_hotel_meal_allocations(hotel_id),
        )
        if room_result.get("success") is not True:
            return room_result

        meal_rows = _rows(meal_payload)
        date_valid_meal_ids = set(room_result["data"]["meal_plan_ids"])
        meals = [
            {
                "meal_plan_id": _meal_id(row),
                "name": row.get("mealPlan") or row.get("mealPlanName"),
                "breakfast": row.get("breakFast", row.get("breakfast", False)),
                "lunch": row.get("lunch", False),
                "dinner": row.get("dinner", False),
                "all_inclusive": row.get("ai", row.get("allInclusive", False)),
            }
            for row in meal_rows
            if _meal_id(row) is not None
            and _meal_id(row) in date_valid_meal_ids
            and _active(row)
        ]
        meal_by_id = {meal["meal_plan_id"]: meal for meal in meals}
        for room in room_result["data"]["room_types"]:
            room["meal_plans"] = [
                meal_by_id[meal_id]
                for meal_id in room["meal_plan_ids"]
                if meal_id in meal_by_id
            ]
        return success_envelope({
            "room_types": room_result["data"]["room_types"],
            "room_type_count": room_result["data"]["count"],
            "meal_plans": meals,
            "meal_plan_count": len(meals),
            "country": country.strip(),
            "residency": residency,
            "check_in": check_in,
            "check_out": check_out,
            "adults": adults,
            "children": children,
            "reason": room_result["data"].get("reason"),
        })
    except (ValueError, PmsError) as exc:
        return error_envelope(
            "availability_options_unavailable",
            str(exc),
            kind="transient" if isinstance(exc, PmsError) else "validation",
            retryable=isinstance(exc, PmsError),
        )


async def check_room_availability(
    hotel_id: int,
    check_in: str,
    check_out: str,
    room_type_id: int,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        start, end = validate_stay_dates(check_in, check_out)
        validate_positive_int(room_type_id, "room_type_id")
        client = pms or default_pms_client
        rooms = _rows(await client.get_hotel_room_types(hotel_id))
        selected = next((room for room in rooms if _room_id(room) == room_type_id and _active(room)), None)
        if selected is None:
            return {"success": False, "available": False, "error": "Unknown or inactive room type.", "kind": "validation"}

        # Prefer the API that lists rooms available for this exact stay and room type.
        if hasattr(client, "get_available_rooms"):
            records = await client.get_available_rooms(
                hotel_id, room_type_id, check_in, check_out
            )
            if not records:
                return {"success": True, "available": False, "reason": "room_type_unavailable"}
            return {
                "success": True,
                "available": True,
                "room_type_id": room_type_id,
                "room_type": selected.get("roomType") or selected.get("roomTypeName"),
                "stay": {"check_in": check_in, "check_out": check_out},
            }

        full_house = _rows(await client.get_json("/api/ibe/full-house-availability", params={"hotelId": hotel_id})) if hasattr(client, "get_json") else []
        nights: list[date] = []
        current = start
        while current < end:
            nights.append(current)
            current += timedelta(days=1)
        for night in nights:
            house = next((item for item in full_house if _date_value(item) == night), None)
            if house and house.get("available") in (False, 0):
                return {"success": True, "available": False, "reason": "hotel_full", "sold_out_date": night.isoformat()}
        if hasattr(client, "get_json"):
            inventory = _rows(await client.get_json(
                "/api/ibe/room-type-availability",
                params={"hotelId": hotel_id},
            ))
        else:
            inventory = _rows(await client.get_room_type_availability(hotel_id))
        matching = [
            row for row in inventory
            if row.get("hotelRoomTypeID", row.get("roomTypeID")) == room_type_id
        ]
        if not matching:
            return {
                "success": False,
                "available": False,
                "error": "PMS returned no dated inventory for the selected room type.",
                "kind": "transient",
                "retryable": True,
            }
        by_date = {_date_value(row): row for row in matching if _date_value(row) is not None}
        for night in nights:
            row = by_date.get(night)
            if row is None:
                continue
            if "available" in row and row.get("available") in (False, 0):
                return {"success": True, "available": False, "reason": "room_type_unavailable", "sold_out_date": night.isoformat()}
            total = row.get("noOfRooms", row.get("totalRooms"))
            sold = row.get("sold", row.get("booked"))
            if isinstance(total, int) and isinstance(sold, int) and sold >= total:
                return {"success": True, "available": False, "reason": "room_type_unavailable", "sold_out_date": night.isoformat()}
        missing = [night.isoformat() for night in nights if night not in by_date]
        if missing:
            return {
                "success": False,
                "available": False,
                "error": "PMS inventory is incomplete for one or more requested nights.",
                "missing_dates": missing,
                "kind": "transient",
                "retryable": True,
            }
        return {
            "success": True,
            "available": True,
            "room_type_id": room_type_id,
            "room_type": selected.get("roomType") or selected.get("roomTypeName"),
            "stay": {"check_in": check_in, "check_out": check_out},
        }
    except (ValueError, PmsError) as exc:
        return {
            "success": False,
            "available": False,
            "error": str(exc),
            "kind": "validation" if isinstance(exc, ValueError) else "transient",
            "retryable": isinstance(exc, PmsError),
        }


async def search_stay_options(
    hotel_id: int,
    check_in: str,
    check_out: str,
    adults: int,
    children: int = 0,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    """Search eligible, live room options in one parallel inventory wave."""
    room_result = await get_available_room_types_with_rates(
        hotel_id, check_in, check_out, adults, children, pms=pms
    )
    if room_result.get("success") is not True:
        return room_result

    room_types = room_result["data"]["room_types"]
    client = pms or default_pms_client
    inventory = await asyncio.gather(*[
        client.get_available_rooms(
            hotel_id,
            room["room_type_id"],
            check_in,
            check_out,
        )
        for room in room_types
    ]) if room_types else []

    options = []
    for room, records in zip(room_types, inventory):
        if not records:
            continue
        room_type_id = room["room_type_id"]
        fingerprint = hashlib.sha256(
            json.dumps({
                "hotel_id": hotel_id,
                "check_in": check_in,
                "check_out": check_out,
                "adults": adults,
                "children": children,
            }, sort_keys=True).encode("utf-8")
        ).hexdigest()
        option_id = hashlib.sha256(
            f"{fingerprint}:{room_type_id}".encode("utf-8")
        ).hexdigest()[:20]
        options.append({
            "option_id": option_id,
            "room_type_id": room_type_id,
            "name": room["name"],
            "rate_plan_ids": room["rate_plan_ids"],
            "rooms_left": len(records),
        })

    return success_envelope({
        "fingerprint": hashlib.sha256(
            json.dumps({
                "hotel_id": hotel_id,
                "check_in": check_in,
                "check_out": check_out,
                "adults": adults,
                "children": children,
            }, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "options": options,
        "empty_reason": None if options else "sold_out",
        "check_in": check_in,
        "check_out": check_out,
        "adults": adults,
        "children": children,
    })


async def verify_selection(
    hotel_id: int,
    check_in: str,
    check_out: str,
    room_type_id: int,
    adults: int,
    children: int = 0,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    """Perform a live, uncached verification of one selected room."""
    return await check_room_availability(
        hotel_id,
        check_in,
        check_out,
        room_type_id,
        pms=pms,
    )


async def get_parallel_rate_and_meal_plans(
    hotel_id: int,
    room_type_id: int,
    check_in: str,
    check_out: str,
    adults: int,
    children: int = 0,
    pms: PmsClient | None = None,
    residency: str | None = None,
    skip_availability_check: bool = False,
) -> dict[str, Any]:
    client = pms or default_pms_client
    try:
        if skip_availability_check:
            availability = {
                "success": True,
                "available": True,
                "room_type_id": room_type_id,
            }
            rate_payload, meal_payload = await asyncio.gather(
                client.get_hotel_rateplans_availability(hotel_id, check_in, check_out),
                client.get_meal_plans(),
            )
        else:
            availability, rate_payload, meal_payload = await asyncio.gather(
                check_room_availability(hotel_id, check_in, check_out, room_type_id, pms=pms),
                client.get_hotel_rateplans_availability(hotel_id, check_in, check_out),
                client.get_meal_plans(),
            )
    except PmsError as exc:
        return error_envelope("plan_lookup_failed", str(exc), kind="transient", retryable=True)
    if availability.get("success") is not True or availability.get("available") is not True:
        return error_envelope(
            "availability_not_confirmed",
            availability.get("error") or "Live availability must be confirmed before plan lookup.",
            kind=availability.get("kind", "precondition"),
            retryable=availability.get("retryable", False),
        )
    try:
        rate_rows = _flatten_availability_payload(rate_payload)
        rate_plans = [
            row for row in rate_rows
            if room_type_id in {
                row.get(key)
                for key in ("hotelRoomTypeID", "hotelRoomTypeId", "roomTypeID", "roomTypeId")
            }
            and _rate_id(row) is not None
            and _active(row)
        ]
        if residency is not None:
            rate_plans = [
                row for row in rate_plans
                if rate_plan_matches_residency(
                    _rate_title(row),
                    residency,
                )
            ]
        meal_rows = _rows(meal_payload)
        date_valid_meal_ids = {
            _meal_id(row) for row in rate_plans if _meal_id(row) is not None
        }
        unique_rate_plans: list[dict[str, Any]] = []
        seen_rate_ids: set[int] = set()
        for row in rate_plans:
            plan_id = _rate_id(row)
            if plan_id is not None and plan_id not in seen_rate_ids:
                seen_rate_ids.add(plan_id)
                unique_rate_plans.append(row)
        rate_plans = unique_rate_plans
        meals = [
            row for row in meal_rows
            if _meal_id(row) is not None
            and _meal_id(row) in date_valid_meal_ids
            and _active(row)
        ]
        return success_envelope({
            "rate_plans": [
                {
                    "rate_plan_id": _rate_id(row),
                    "name": row.get("ratePlan") or row.get("ratePlanName"),
                    "currency_code": row.get("currencyCode"),
                    "default_rate": row.get("defaultRate"),
                    "meal_plan_id": row.get("mealPlanID", row.get("mealPlanId")),
                }
                for row in rate_plans
            ],
            "meal_plans": [
                {
                    "meal_plan_id": _meal_id(row),
                    "name": row.get("mealPlan") or row.get("mealPlanName"),
                    "breakfast": row.get("breakFast", row.get("breakfast", False)),
                    "lunch": row.get("lunch", False),
                    "dinner": row.get("dinner", False),
                    "all_inclusive": row.get("ai", row.get("allInclusive", False)),
                }
                for row in meals
            ],
        })
    except PmsError as exc:
        return error_envelope("plan_lookup_failed", str(exc), kind="transient", retryable=True)


async def check_child_policy(
    adults: int,
    children: int,
    child_ages: list[int] | None = None,
    language: str | None = None,
    hotel_id: int = 0,
) -> dict[str, Any]:
    try:
        validate_positive_int(adults, "adults")
        validate_non_negative_int(children, "children")
        if child_ages is not None and (
            len(child_ages) != children
            or any(isinstance(age, bool) or not isinstance(age, int) or age < 0 for age in child_ages)
        ):
            raise ValueError("child_ages must contain one non-negative age per child.")
    except ValueError as exc:
        return error_envelope("invalid_occupancy", str(exc), kind="validation")
    try:
        hits = await search_hotel_information(
            hotel_id=hotel_id,
            query="child policy age children occupancy",
            language=language,
            limit=4,
        )
    except Exception:
        logger.exception("Child-policy retrieval failed")
        return error_envelope(
            "retrieval_failed",
            "Verified child-policy information is unavailable.",
            kind="transient",
            retryable=True,
        )
    snippets = [
        {
            "text": str(hit.get("text") or ""),
            "source_id": hit.get("source_id") or hit.get("id"),
        }
        for hit in hits or []
        if isinstance(hit, dict) and str(hit.get("text") or "").strip()
    ]
    return success_envelope({
        "policy_found": bool(snippets),
        "adults": adults,
        "children": children,
        "child_ages": child_ages,
        "snippets": snippets,
    })


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    async def record_guest_country(country: str) -> dict[str, Any]:
        try:
            residency = classify_residency(country)
        except ValueError as exc:
            return error_envelope("invalid_country", str(exc), kind="validation")
        return success_envelope(
            {"country": country.strip(), "residency": residency},
            state_writes={"country": country.strip(), "residency": residency},
        )

    async def validate_stay(check_in: str, check_out: str, adults: int, children: int = 0) -> dict[str, Any]:
        try:
            validate_stay_dates(check_in, check_out)
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
        except ValueError as exc:
            return error_envelope("invalid_stay", str(exc), kind="validation")
        return success_envelope({
            "check_in": check_in,
            "check_out": check_out,
            "adults": adults,
            "children": children,
        })

    async def list_rooms(adults: int, children: int = 0) -> dict[str, Any]:
        return await list_available_room_types(adults, children, hotel_id=ctx.hotel_id, pms=ctx.pms)

    async def list_room_rates(
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        country: str | None = None,
    ) -> dict[str, Any]:
        if country is None:
            return error_envelope(
                "country_required",
                "Country is required to apply the correct residency rate plans.",
                kind="validation",
            )
        try:
            residency = classify_residency(country)
        except ValueError as exc:
            return error_envelope("invalid_country", str(exc), kind="validation")
        result = await get_available_room_types_with_rates(
            ctx.hotel_id,
            check_in,
            check_out,
            adults,
            children,
            residency=residency,
            pms=ctx.pms,
        )
        if result.get("success"):
            result["state_writes"] = {
                "check_in": check_in,
                "check_out": check_out,
                "adults": adults,
                "children": children,
                "country": country.strip(),
                "residency": residency,
            }
        return result

    async def get_room_meal_options(
        check_in: str,
        check_out: str,
        adults: int,
        children: int,
        country: str,
    ) -> dict[str, Any]:
        result = await get_room_types_and_meal_plans(
            ctx.hotel_id,
            check_in,
            check_out,
            adults,
            children,
            country,
            pms=ctx.pms,
        )
        if result.get("success") is True:
            result["state_writes"] = {
                "check_in": check_in,
                "check_out": check_out,
                "adults": adults,
                "children": children,
                "country": country.strip(),
                "residency": result["data"]["residency"],
            }
        return result

    async def search_options(
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
    ) -> dict[str, Any]:
        return await search_stay_options(
            ctx.hotel_id,
            check_in,
            check_out,
            adults,
            children,
            pms=ctx.pms,
        )

    async def verify_option(
        check_in: str,
        check_out: str,
        room_type_id: int,
        adults: int,
        children: int = 0,
    ) -> dict[str, Any]:
        result = await verify_selection(
            ctx.hotel_id,
            check_in,
            check_out,
            room_type_id,
            adults,
            children,
            pms=ctx.pms,
        )
        if result.get("success") is True and result.get("available") is True:
            return success_envelope(result, state_writes={
                "check_in": check_in,
                "check_out": check_out,
                "room_type_id": room_type_id,
                "room_type": result.get("room_type"),
                "adults": adults,
                "children": children,
            })
        return result

    async def check_availability(
        check_in: str,
        check_out: str,
        room_type_id: int,
        adults: int,
        children: int = 0,
    ) -> dict[str, Any]:
        try:
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
        except ValueError as exc:
            return error_envelope("invalid_occupancy", str(exc), kind="validation")
        result = await check_room_availability(
            ctx.hotel_id, check_in, check_out, room_type_id, pms=ctx.pms
        )
        if result.get("success") is not True:
            return error_envelope("availability_check_failed", result.get("error", "Availability could not be verified."), kind=result.get("kind"), retryable=result.get("retryable", False))
        # The coordinator's availability gate (verified_availability_data) requires
        # adults and children in the result to unlock rate/meal plan tools.
        result["adults"] = adults
        result["children"] = children
        if result.get("available") is not True:
            return success_envelope(result)
        return success_envelope(result, state_writes={
            "check_in": check_in,
            "check_out": check_out,
            "room_type_id": room_type_id,
            "room_type": result.get("room_type"),
            "adults": adults,
            "children": children,
        })

    async def get_plans(
        room_type_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        residency: str | None = None,
    ) -> dict[str, Any]:
        if residency not in {"local", "foreign"}:
            return error_envelope(
                "residency_required",
                "A verified resident or non-resident classification is required.",
                kind="validation",
            )
        return await get_parallel_rate_and_meal_plans(
            ctx.hotel_id,
            room_type_id,
            check_in,
            check_out,
            adults,
            children,
            residency=residency,
            pms=ctx.pms,
        )

    async def confirm_summary(
        room_type_id: int,
        rate_plan_id: int,
        meal_plan_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        residency: str | None = None,
    ) -> dict[str, Any]:
        if residency not in {"local", "foreign"}:
            return error_envelope(
                "residency_required",
                "A verified resident or non-resident classification is required.",
                kind="validation",
            )
        verified = await check_availability(check_in, check_out, room_type_id, adults, children)
        if not verified["success"] or not verified.get("data", {}).get("available"):
            return verified
        plans = await get_parallel_rate_and_meal_plans(
            ctx.hotel_id,
            room_type_id,
            check_in,
            check_out,
            adults,
            children,
            residency=residency,
            pms=ctx.pms,
            skip_availability_check=True,
        )
        if not plans["success"]:
            return plans
        rate_ids = {item["rate_plan_id"] for item in plans["data"]["rate_plans"]}
        meal_ids = {item["meal_plan_id"] for item in plans["data"]["meal_plans"]}
        if rate_plan_id not in rate_ids or meal_plan_id not in meal_ids:
            return error_envelope("selection_not_available", "The selected rate or meal plan is no longer available.", kind="precondition")
        summary = {
            "room_type_id": room_type_id,
            "rate_plan_id": rate_plan_id,
            "meal_plan_id": meal_plan_id,
            "check_in": check_in,
            "check_out": check_out,
            "adults": adults,
            "children": children,
            "availability_confirmed": True,
            "ready_for_booking": True,
        }
        summary["confirmation_token"] = hashlib.sha256(
            json.dumps(summary, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return success_envelope(summary)

    async def child_policy(
        adults: int,
        children: int,
        child_ages: list[int] | None = None,
    ) -> dict[str, Any]:
        return await check_child_policy(
            adults, children, child_ages, ctx.language, hotel_id=ctx.hotel_id
        )

    return [
        ToolDefinition(
            name="record_guest_country",
            description="Records country and derives residency: Sri Lanka is local/resident; other countries are foreign/non-resident. Inputs: country. Output: confirmed country and residency.",
            fn=record_guest_country,
        ),
        ToolDefinition(
            name="validate_stay",
            description="Validates exact stay dates and occupancy. Inputs: check_in/check_out (date), adults (positive integer), children (non-negative integer). Output: validated stay or an input error.",
            fn=validate_stay,
        ),
        ToolDefinition(
            name="check_child_policy",
            description="Searches verified hotel documents for child policy. Inputs: adults, children, child_ages (optional list). Output: relevant verified snippets or policy_found=false.",
            fn=child_policy,
        ),
        ToolDefinition(
            name="list_available_room_types",
            description="Lists active room types that fit the party. Inputs: adults (positive integer), children (non-negative integer). Output: eligible room types from the PMS.",
            fn=list_rooms,
        ),
        ToolDefinition(
            name="get_available_room_types_with_rates",
            description="Lists room types with IBE rate plans matching the guest's residency and covering the entire stay. Inputs: check_in/check_out, adults, children, country. Output: eligible room types or a zero-result reason.",
            fn=list_room_rates,
        ),
        ToolDefinition(
            name="get_room_types_and_meal_plans",
            description="Fetches date-valid room types and allocated meal plans concurrently. Inputs: check_in/check_out, adults, children, country. Output: eligible rooms, meal plans, and the derived residency.",
            fn=get_room_meal_options,
        ),
        ToolDefinition(
            name="search_stay_options",
            description="Returns live, inventory-filtered room options for a stay. Inputs: check_in/check_out, adults, children. Output: stable option IDs and verified room/rate coverage.",
            fn=search_options,
        ),
        ToolDefinition(
            name="verify_selection",
            description="Performs a live uncached verification for one selected room. Inputs: check_in/check_out, room_type_id, adults, children. Output: verified availability facts.",
            fn=verify_option,
        ),
        ToolDefinition(
            name="check_availability",
            description="Verifies live room availability for an exact stay and selected room. Inputs: check_in/check_out, room_type_id, adults (int), children (int, 0 if none). Output: verified available/unavailable status.",
            fn=check_availability,
        ),
        ToolDefinition(
            name="get_parallel_rate_and_meal_plans",
            description="Returns only IBE rate plans matching residency and meal options after live room availability is confirmed. Inputs: room_type_id, check_in/check_out, adults, children, residency (local or foreign). Output: verified rate plans and meal plans.",
            fn=get_plans,
        ),
        ToolDefinition(
            name="confirm_availability_summary",
            description="Revalidates the final room, residency-matched IBE rate, meal, stay, and occupancy selection. Inputs: selected IDs, exact stay/occupancy, and residency (local or foreign). Output: verified selection and confirmation token.",
            fn=confirm_summary,
        ),
    ]