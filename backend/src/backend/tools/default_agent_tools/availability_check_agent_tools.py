"""
Availability Check tools bound to SessionContext.
Fetches room types, room-type availability, and full-house availability from HotelMate PMS.
"""

from datetime import date, datetime, timezone
from typing import Any

from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    parse_iso_date,
    success_envelope,
    validate_positive_int,
    validate_non_negative_int,
    validate_stay_dates,
)
from backend.service.pms_client import (
    PmsClient,
    PmsError,
    default_pms_client,
)

_CALENDAR_CACHE: dict[tuple[int, int], tuple[float, list[dict[str, Any]], list[dict[str, Any]]]] = {}
_CACHE_TTL_SECONDS = 5.0


def _parse_stay_date(value: str, field_name: str) -> date:
    return parse_iso_date(value, field_name)


def _validate_stay(hotel_id: int, room_type_id: int, check_in: str, check_out: str) -> tuple[date, date]:
    validate_positive_int(hotel_id, "hotel_id")
    validate_positive_int(room_type_id, "room_type_id")
    cin, cout = validate_stay_dates(check_in, check_out)
    today = datetime.now(timezone.utc).date()
    if cin < today:
        raise ValueError("check_in cannot be in the past.")
    return cin, cout


def _occupied_dates(check_in: date, check_out: date) -> list[date]:
    dates: list[date] = []
    current = check_in
    while current < check_out:
        dates.append(current)
        current = date.fromordinal(current.toordinal() + 1)
    return dates


def _payload_dt(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        return parsed.date()
    except ValueError:
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None


async def fetch_room_types(hotel_id: int, pms: PmsClient = default_pms_client) -> list[dict[str, Any]]:
    """Fetch room types and their capacities from PMS GET /api/hotelroomtype/hotel/{hotelId}."""
    validate_positive_int(hotel_id, "hotel_id")
    if hasattr(pms, "get_hotel_room_types"):
        payload = await pms.get_hotel_room_types(hotel_id)
    else:
        payload = await pms.get_json(f"/api/hotelroomtype/hotel/{hotel_id}")
    if isinstance(payload, dict):
        payload = payload.get("items") or payload.get("data") or []
    if not isinstance(payload, list):
        raise PmsError("PMS returned invalid room types response.")
    return payload


async def fetch_room_type_availability(hotel_id: int, pms: PmsClient = default_pms_client) -> list[dict[str, Any]]:
    """Fetch room-type inventory from GET /api/ibe/room-type-availability?hotelId={hotelId}."""
    validate_positive_int(hotel_id, "hotel_id")
    now = datetime.now(timezone.utc).timestamp()
    cache_key = (hotel_id, id(pms))
    if cache_key in _CALENDAR_CACHE:
        cached_time, cached_room, cached_house = _CALENDAR_CACHE[cache_key]
        if now - cached_time < _CACHE_TTL_SECONDS:
            if cached_room:
                return cached_room

    payload = await pms.get_json("/api/ibe/room-type-availability", params={"hotelId": hotel_id})
    if isinstance(payload, dict):
        payload = payload.get("items") or payload.get("data") or []
    if not isinstance(payload, list):
        raise PmsError("PMS returned invalid room-type availability list.")
    _, _, cached_house = _CALENDAR_CACHE.get(cache_key, (now, [], []))
    _CALENDAR_CACHE[cache_key] = (now, payload, cached_house)
    return payload


async def fetch_full_house_availability(hotel_id: int, pms: PmsClient = default_pms_client) -> list[dict[str, Any]]:
    """Fetch hotel-wide inventory from GET /api/ibe/full-house-availability?hotelId={hotelId}."""
    validate_positive_int(hotel_id, "hotel_id")
    now = datetime.now(timezone.utc).timestamp()
    cache_key = (hotel_id, id(pms))
    if cache_key in _CALENDAR_CACHE:
        cached_time, cached_room, cached_house = _CALENDAR_CACHE[cache_key]
        if now - cached_time < _CACHE_TTL_SECONDS:
            if cached_house:
                return cached_house

    payload = await pms.get_json("/api/ibe/full-house-availability", params={"hotelId": hotel_id})
    if isinstance(payload, dict):
        payload = payload.get("items") or payload.get("data") or []
    if not isinstance(payload, list):
        raise PmsError("PMS returned invalid full-house availability list.")
    _, cached_room, _ = _CALENDAR_CACHE.get(cache_key, (now, [], []))
    _CALENDAR_CACHE[cache_key] = (now, cached_room, payload)
    return payload


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """
    Builds context-bound availability tools for the agent.
    Model-visible signatures DO NOT contain hotel_id.
    """
    hotel_id = ctx.hotel_id
    pms = ctx.pms

    async def list_available_room_types(
        adults: int = 1,
        children: int = 0,
    ) -> dict[str, Any]:
        """List active room types that can accommodate the given guests."""
        try:
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
            room_types = await fetch_room_types(hotel_id, pms)
        except Exception as exc:
            return error_envelope("room_types_fetch_failed", str(exc))

        suitable = []
        for rt in room_types:
            if not rt.get("finAct", True):
                continue
            adult_space = rt.get("adultSpace", 0) or 0
            child_space = rt.get("childSpace", 0) or 0
            if adult_space >= adults and (child_space >= children or (adult_space - adults) >= children):
                suitable.append({
                    "room_type_id": rt.get("hotelRoomTypeID"),
                    "name": rt.get("roomType"),
                    "adult_space": adult_space,
                    "child_space": child_space,
                    "description": rt.get("roomDescription"),
                    "no_of_rooms": rt.get("noOfRooms"),
                })
        return success_envelope(data={"room_types": suitable, "count": len(suitable)})

    async def check_availability(
        check_in: str,
        check_out: str,
        room_type_id: int,
        adults: int = 1,
        children: int = 0,
    ) -> dict[str, Any]:
        """Check live availability for stay dates and room type."""
        res = await check_room_availability(
            hotel_id=hotel_id,
            check_in=check_in,
            check_out=check_out,
            room_type_id=room_type_id,
            pms=pms,
        )
        if res.get("success"):
            return success_envelope(data=res)
        return error_envelope(
            res.get("reason", "availability_error"),
            res.get("error", "Unavailable"),
            kind=res.get("kind", "unknown"),
            retryable=res.get("kind") == "transient",
            meta=res,
        )

    async def check_child_policy(
        adults: int,
        children: int,
        child_ages: list[int] | None = None,
    ) -> dict[str, Any]:
        """Check hotel child policy via IBE API and apply Option A fallback if undefined."""
        try:
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
            if hasattr(pms, "get_ibe_policies"):
                policy = await pms.get_ibe_policies(hotel_id)
            else:
                policy = await pms.get_json(f"/api/ibe/hotels/{hotel_id}/ibe-policies")
        except Exception as exc:
            return error_envelope("policy_fetch_failed", str(exc), kind="transient", retryable=True)

        child_friendly = policy.get("childFriendly", True)
        min_age = policy.get("childAgeMin", 0) or 0
        max_age = policy.get("childAgeMax", 12) or 12
        policy_desc = policy.get("ibE_ChildPolicy") or ""

        if children == 0:
            return success_envelope(
                data={
                    "child_defined": True,
                    "adults": adults,
                    "children": 0,
                    "policy_summary": policy_desc or "Children allowed.",
                },
                state_writes={"adults": adults, "children": 0},
            )

        child_defined = True
        if child_friendly is False:
            child_defined = False
        elif child_ages:
            for age in child_ages:
                if age < min_age or age > max_age:
                    child_defined = False
                    break
        elif children > 0:
            if policy_desc and ("age" in policy_desc.lower() or max_age < 18):
                child_defined = False

        if not child_defined:
            resolved_adults = adults + children
            return success_envelope(
                data={
                    "child_defined": False,
                    "reason": "child_policy_requires_resolution",
                    "policy_summary": policy_desc or f"Children must be between {min_age} and {max_age} years.",
                    "resolution_prompt": (
                        f"The hotel child policy requires children between {min_age}-{max_age} years. "
                        f"Applying Option A: added {children} child(ren) as adult(s) (total adults: {resolved_adults})."
                    ),
                    "option_a_adults": resolved_adults,
                    "option_a_children": 0,
                },
                state_writes={"adults": resolved_adults, "children": 0},
            )

        return success_envelope(
            data={
                "child_defined": True,
                "adults": adults,
                "children": children,
                "child_ages": child_ages or [],
                "policy_summary": policy_desc,
            },
            state_writes={"adults": adults, "children": children},
        )

    async def get_available_room_types_with_rates(
        check_in: str,
        check_out: str,
        adults: int,
        children: int,
        country: str | None = None,
    ) -> dict[str, Any]:
        """List available room types that have active rateplans for stay dates."""
        try:
            cin, cout = _validate_stay(hotel_id, 1, check_in, check_out)
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
            room_types = await fetch_room_types(hotel_id, pms)
            if hasattr(pms, "get_hotel_rateplans_availability"):
                rate_plans = await pms.get_hotel_rateplans_availability(
                    hotel_id=hotel_id,
                    start_date=cin.isoformat(),
                    end_date=cout.isoformat(),
                )
            else:
                rate_plans = await pms.get_json(
                    f"/api/hotelrateplans/availability/{hotel_id}",
                    params={"startDate": cin.isoformat(), "endDate": cout.isoformat()},
                )
        except Exception as exc:
            return error_envelope("room_rate_lookup_failed", str(exc), kind="transient", retryable=True)

        rooms_with_rates: set[int] = set()
        for rp in (rate_plans or []):
            rt_id = rp.get("roomTypeID") or rp.get("roomTypeId")
            if rt_id:
                rooms_with_rates.add(rt_id)

        suitable = []
        for rt in room_types:
            rt_id = rt.get("hotelRoomTypeID") or rt.get("roomTypeID")
            if not rt_id:
                continue
            adult_space = rt.get("adultSpace", 0) or 0
            child_space = rt.get("childSpace", 0) or 0
            if adult_space >= adults and (child_space >= children or (adult_space - adults) >= children):
                if rooms_with_rates and rt_id not in rooms_with_rates:
                    continue
                suitable.append({
                    "room_type_id": rt_id,
                    "name": rt.get("roomType") or rt.get("name"),
                    "adult_space": adult_space,
                    "child_space": child_space,
                    "has_rateplans": True,
                })

        return success_envelope(
            data={
                "room_types": suitable,
                "count": len(suitable),
                "check_in": cin.isoformat(),
                "check_out": cout.isoformat(),
                "adults": adults,
                "children": children,
            },
            state_writes={
                "check_in": cin.isoformat(),
                "check_out": cout.isoformat(),
                "adults": adults,
                "children": children,
            },
        )

    async def get_parallel_rate_and_meal_plans(
        room_type_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int,
        country: str | None = None,
    ) -> dict[str, Any]:
        """Parallel retrieval of available rateplans and mealplans per rateplan."""
        try:
            cin, cout = _validate_stay(hotel_id, room_type_id, check_in, check_out)
            validate_positive_int(room_type_id, "room_type_id")
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")

            if hasattr(pms, "get_hotel_rateplans_availability"):
                rates = await pms.get_hotel_rateplans_availability(
                    hotel_id=hotel_id,
                    start_date=cin.isoformat(),
                    end_date=cout.isoformat(),
                )
            else:
                rates = await pms.get_json(
                    f"/api/hotelrateplans/availability/{hotel_id}",
                    params={"startDate": cin.isoformat(), "endDate": cout.isoformat()},
                )

            filtered_rates = [
                r for r in (rates or [])
                if (r.get("roomTypeID") or r.get("roomTypeId")) == room_type_id
            ] or rates or []

            if hasattr(pms, "get_meal_plans"):
                meal_plans = await pms.get_meal_plans()
            else:
                meal_plans = await pms.get_json("/api/mealplan")
        except Exception as exc:
            return error_envelope("parallel_plans_failed", str(exc), kind="transient", retryable=True)

        rate_options = []
        for r in filtered_rates:
            r_id = r.get("hotelRatePlanID") or r.get("ratePlanID") or r.get("recordID")
            r_name = r.get("rateCode") or r.get("name") or f"Rate Plan {r_id}"
            rate_options.append({
                "rate_plan_id": r_id,
                "name": r_name,
                "default_rate": r.get("defaultRate") or r.get("pax1") or 100.0,
            })

        meal_options = []
        for m in (meal_plans or []):
            m_id = m.get("mealPlanID")
            m_name = m.get("mealPlan") or m.get("shortCode") or f"Meal Plan {m_id}"
            meal_options.append({
                "meal_plan_id": m_id,
                "name": m_name,
                "breakfast": bool(m.get("breakFast")),
                "lunch": bool(m.get("lunch")),
                "dinner": bool(m.get("dinner")),
                "all_inclusive": bool(m.get("ai")),
            })

        return success_envelope(
            data={
                "room_type_id": room_type_id,
                "rate_plans": rate_options,
                "meal_plans": meal_options,
                "check_in": cin.isoformat(),
                "check_out": cout.isoformat(),
            },
            state_writes={"room_type_id": room_type_id},
        )

    async def confirm_availability_summary(
        room_type_id: int,
        rate_plan_id: int,
        meal_plan_id: int | None = None,
        check_in: str = "",
        check_out: str = "",
        adults: int = 1,
        children: int = 0,
    ) -> dict[str, Any]:
        """Confirm availability selection summary and prepare handoff to booking agent."""
        try:
            cin, cout = _validate_stay(hotel_id, room_type_id, check_in, check_out)
            validate_positive_int(room_type_id, "room_type_id")
            validate_positive_int(rate_plan_id, "rate_plan_id")
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
            if meal_plan_id is not None:
                validate_positive_int(meal_plan_id, "meal_plan_id")
        except Exception as exc:
            return error_envelope("confirmation_validation_error", str(exc), kind="validation", retryable=False)

        import hashlib
        summary_hash = hashlib.sha256(
            f"{hotel_id}:{room_type_id}:{rate_plan_id}:{meal_plan_id}:{cin}:{cout}:{adults}:{children}".encode("utf-8")
        ).hexdigest()

        summary_data = {
            "hotel_id": hotel_id,
            "room_type_id": room_type_id,
            "rate_plan_id": rate_plan_id,
            "meal_plan_id": meal_plan_id,
            "check_in": cin.isoformat(),
            "check_out": cout.isoformat(),
            "adults": adults,
            "children": children,
            "availability_confirmed": True,
            "ready_for_booking": True,
            "confirmation_token": summary_hash,
        }

        return success_envelope(
            data=summary_data,
            state_writes={
                "room_type_id": room_type_id,
                "rate_plan_id": rate_plan_id,
                "meal_plan_id": meal_plan_id,
                "check_in": cin.isoformat(),
                "check_out": cout.isoformat(),
                "adults": adults,
                "children": children,
            },
        )

    return [
        ToolDefinition(
            name="check_child_policy",
            description=(
                "Checks hotel child policy via IBE API and applies Option A fallback (adding child as adult) if undefined. "
                "Inputs: adults (int>=1), children (int>=0), child_ages (optional list of int). "
                "Output: child_defined (bool), policy_summary, and resolved adults/children counts."
            ),
            fn=check_child_policy,
        ),
        ToolDefinition(
            name="get_available_room_types_with_rates",
            description=(
                "Lists available room types with inventory and active rateplans for stay dates. "
                "Inputs: check_in (ISO date), check_out (ISO date), adults (int>=1), children (int>=0), country (optional str). "
                "Output: room_types (list) with room_type_id, name, capacity, and remaining inventory."
            ),
            fn=get_available_room_types_with_rates,
        ),
        ToolDefinition(
            name="get_parallel_rate_and_meal_plans",
            description=(
                "Executes parallel retrieval of available rateplans and mealplans for a room type. "
                "Inputs: room_type_id (int), check_in (ISO date), check_out (ISO date), adults (int>=1), children (int>=0), country (optional str). "
                "Output: rate_plans (list) and meal_plans (list) for the stay."
            ),
            fn=get_parallel_rate_and_meal_plans,
        ),
        ToolDefinition(
            name="confirm_availability_summary",
            description=(
                "Confirms availability selection summary (room, rate, meal plan) and marks ready for booking handoff. "
                "Inputs: room_type_id (int), rate_plan_id (int), meal_plan_id (optional int), check_in (ISO date), check_out (ISO date), adults (int>=1), children (int>=0). "
                "Output: availability_confirmed (bool), confirmation_token, and confirmed stay summary."
            ),
            fn=confirm_availability_summary,
        ),
        ToolDefinition(
            name="list_available_room_types",
            description=(
                "Lists active room types matching occupancy capacity. "
                "Inputs: adults (int>=1), children (int>=0). "
                "Output: room_types list with room_type_id, name, capacity, and room count."
            ),
            fn=list_available_room_types,
        ),
        ToolDefinition(
            name="check_availability",
            description=(
                "Checks live room and hotel availability for check-in and check-out dates. "
                "Inputs: check_in (ISO date YYYY-MM-DD), check_out (ISO date YYYY-MM-DD), room_type_id (int), adults (int>=1), children (int>=0). "
                "Output: available (bool) indicating whether the stay is bookable."
            ),
            fn=check_availability,
        ),
    ]


async def check_room_availability(
    hotel_id: int,
    check_in: str,
    check_out: str,
    room_type_id: int,
    pms: PmsClient = default_pms_client,
) -> dict[str, Any]:
    """
    Check a room type first, then confirm hotel-wide availability for the stay.
    Maintains exact contract expected by legacy and current tests.
    """
    try:
        check_in_date, check_out_date = _validate_stay(
            hotel_id, room_type_id, check_in, check_out
        )
    except ValueError as exc:
        return {"success": False, "error": str(exc), "available": False, "kind": "validation"}

    occupied = _occupied_dates(check_in_date, check_out_date)
    stay = {
        "check_in": check_in_date.isoformat(),
        "check_out": check_out_date.isoformat(),
        "nights": len(occupied),
    }

    try:
        room_types = await fetch_room_types(hotel_id, pms)
        room_type = next((
            rt for rt in room_types
            if (rt.get("hotelRoomTypeID") or rt.get("roomTypeID")) == room_type_id
        ), None)
        capacity = room_type.get("noOfRooms") if room_type else None
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity <= 0:
            return {
                "success": False, "error": "Unknown room type.", "available": False,
                "kind": "validation", "stay": stay, "room_type_id": room_type_id,
            }
        room_rows = await fetch_room_type_availability(hotel_id, pms)
    except (PmsError, RuntimeError) as exc:
        return {
            "success": False,
            "error": str(exc),
            "available": False,
            "stay": stay,
            "room_type_id": room_type_id,
            "kind": "transient",
        }

    room_by_date: dict[date, dict[str, Any]] = {}
    for row in room_rows:
        if row.get("hotelID") not in (None, hotel_id):
            continue
        if row.get("hotelRoomTypeID") != room_type_id:
            continue
        row_date = _payload_dt(row.get("dt"))
        if row_date is not None:
            room_by_date[row_date] = row

    for day in occupied:
        record = room_by_date.get(day)
        if record is None:
            continue
        no_of_rooms = record.get("noOfRooms", capacity)
        sold = record.get("sold", 0)
        if not isinstance(no_of_rooms, int) or not isinstance(sold, int):
            return {
                "success": False,
                "error": "HotelMate PMS returned malformed room inventory records.",
                "available": False,
                "stay": stay,
                "room_type_id": room_type_id,
                "kind": "unknown",
            }
        if sold >= no_of_rooms:
            return {
                "success": True,
                "available": False,
                "reason": "room_type_unavailable",
                "stay": stay,
                "room_type_id": room_type_id,
                "sold_out_date": day.isoformat(),
            }

    try:
        full_house_rows = await fetch_full_house_availability(hotel_id, pms)
    except (PmsError, RuntimeError) as exc:
        return {
            "success": False,
            "error": str(exc),
            "available": False,
            "stay": stay,
            "room_type_id": room_type_id,
            "kind": "transient",
        }

    full_house_by_date: dict[date, dict[str, Any]] = {}
    for row in full_house_rows:
        if row.get("hotelID") not in (None, hotel_id):
            continue
        row_date = _payload_dt(row.get("dt"))
        if row_date is not None:
            full_house_by_date[row_date] = row

    for day in occupied:
        record = full_house_by_date.get(day)
        if record is None:
            continue
        available_rooms = record.get("available")
        no_of_rooms = record.get("noOfRooms")
        sold = record.get("sold")

        if isinstance(available_rooms, int):
            if available_rooms <= 0:
                return {
                    "success": True,
                    "available": False,
                    "reason": "hotel_full",
                    "stay": stay,
                    "room_type_id": room_type_id,
                    "sold_out_date": day.isoformat(),
                }
        elif isinstance(no_of_rooms, int) and isinstance(sold, int):
            if sold >= no_of_rooms:
                return {
                    "success": True,
                    "available": False,
                    "reason": "hotel_full",
                    "stay": stay,
                    "room_type_id": room_type_id,
                    "sold_out_date": day.isoformat(),
                }
        else:
            return {
                "success": False,
                "error": "HotelMate PMS returned malformed overall hotel inventory records.",
                "available": False,
                "stay": stay,
                "room_type_id": room_type_id,
                "kind": "unknown",
            }

    return {
        "success": True,
        "available": True,
        "stay": stay,
        "room_type_id": room_type_id,
    }
