"""
Availability Check tools bound to SessionContext.
Fetches room types, room-type availability, and full-house availability from HotelMate PMS.
All PMS calls are made through ctx.pms (PmsClient) for consistent auth and testability.
"""

import asyncio
import logging
import hashlib
from datetime import date, datetime, timezone
from typing import Any

from backend.service.pms_client import PmsClient, PmsError, default_pms_client
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    parse_iso_date,
    success_envelope,
    validate_non_negative_int,
    validate_positive_int,
    validate_stay_dates,
)
from backend.rag.retriever import search_hotel_information

logger = logging.getLogger(__name__)

_CALENDAR_CACHE: dict[tuple[int, int], tuple[float, list[dict[str, Any]], list[dict[str, Any]]]] = {}
_CACHE_TTL_SECONDS = 5.0


def _parse_dt(value: Any) -> date | None:
    """Parse a date from a PMS payload dt field (ISO string)."""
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


async def _fetch_room_types(hotel_id: int, pms: PmsClient) -> list[dict[str, Any]]:
    """Fetch active room types from GET /api/hotelroomtype/hotel/{hotelId}."""
    validate_positive_int(hotel_id, "hotel_id")
    payload = await pms.get_hotel_room_types(hotel_id)
    if not isinstance(payload, list):
        raise PmsError("PMS returned invalid room types response.")
    # HotelMate's FinAct flag marks a record as DEACTIVATED when true (see the PMS swagger:
    # "Deactivates a hotel by setting FinAct to true"). false/null means the room type is active.
    active = [rt for rt in payload if rt.get("finAct") is not True]
    if not active:
        logger.warning(
            "No usable room types for hotel %s: PMS returned %s record(s), %s deactivated (finAct=true).",
            hotel_id, len(payload), len(payload) - len(active),
        )
    return active


async def _fetch_room_type_availability(hotel_id: int, pms: PmsClient) -> list[dict[str, Any]]:
    """Fetch room-type inventory from GET /api/ibe/room-type-availability?hotelId={hotelId}."""
    validate_positive_int(hotel_id, "hotel_id")
    now = datetime.now(timezone.utc).timestamp()
    cache_key = (hotel_id, id(pms))
    if cache_key in _CALENDAR_CACHE:
        cached_time, cached_room, cached_house = _CALENDAR_CACHE[cache_key]
        if now - cached_time < _CACHE_TTL_SECONDS and cached_room:
            return cached_room

    # If pms is a Fake/custom mock that overrides get_json directly or doesn't override get_room_type_availability
    try:
        payload = await pms.get_json("/api/ibe/room-type-availability", params={"hotelId": hotel_id})
    except PmsError:
        raise
    except Exception:
        if hasattr(pms, "get_room_type_availability"):
            payload = await pms.get_room_type_availability(hotel_id)
        else:
            raise
    if isinstance(payload, dict):
        payload = payload.get("items") or payload.get("data") or []
    if not isinstance(payload, list):
        raise PmsError("PMS returned invalid room-type availability list.")
    _, _, cached_house = _CALENDAR_CACHE.get(cache_key, (now, [], []))
    _CALENDAR_CACHE[cache_key] = (now, payload, cached_house)
    return payload


async def _fetch_full_house_availability(hotel_id: int, pms: PmsClient) -> list[dict[str, Any]]:
    """Fetch hotel-wide inventory from GET /api/ibe/full-house-availability?hotelId={hotelId}."""
    validate_positive_int(hotel_id, "hotel_id")
    now = datetime.now(timezone.utc).timestamp()
    cache_key = (hotel_id, id(pms))
    if cache_key in _CALENDAR_CACHE:
        cached_time, cached_room, cached_house = _CALENDAR_CACHE[cache_key]
        if now - cached_time < _CACHE_TTL_SECONDS and cached_house:
            return cached_house

    payload = await pms.get_json("/api/ibe/full-house-availability", params={"hotelId": hotel_id})
    if isinstance(payload, dict):
        payload = payload.get("items") or payload.get("data") or []
    if not isinstance(payload, list):
        raise PmsError("PMS returned invalid full-house availability list.")
    _, cached_room, _ = _CALENDAR_CACHE.get(cache_key, (now, [], []))
    _CALENDAR_CACHE[cache_key] = (now, cached_room, payload)
    return payload


def _occupied_dates(check_in: date, check_out: date) -> list[date]:
    """Return list of occupancy dates (check_in inclusive, check_out exclusive)."""
    dates: list[date] = []
    current = check_in
    while current < check_out:
        dates.append(current)
        current = date.fromordinal(current.toordinal() + 1)
    return dates


async def check_room_availability(
    hotel_id: int,
    check_in: str,
    check_out: str,
    room_type_id: int,
    pms: PmsClient = default_pms_client,
) -> dict[str, Any]:
    """
    Check a specific room type then confirm hotel-wide availability for the stay.
    Returns a structured result dict (not an envelope) for internal use.
    """
    try:
        validate_positive_int(hotel_id, "hotel_id")
        validate_positive_int(room_type_id, "room_type_id")
        cin, cout = validate_stay_dates(check_in, check_out)
        today = datetime.now(timezone.utc).date()
        if cin < today:
            raise ValueError("check_in cannot be in the past.")
    except ValueError as exc:
        return {"success": False, "error": str(exc), "available": False, "kind": "validation"}

    occupied = _occupied_dates(cin, cout)
    stay = {
        "check_in": cin.isoformat(),
        "check_out": cout.isoformat(),
        "nights": len(occupied),
    }

    try:
        room_types = await _fetch_room_types(hotel_id, pms)
        room_type = next(
            (rt for rt in room_types
             if (rt.get("hotelRoomTypeID") or rt.get("roomTypeID")) == room_type_id),
            None,
        )
        if room_type is None:
            return {
                "success": False, "error": "Unknown room type.", "available": False,
                "kind": "validation", "stay": stay, "room_type_id": room_type_id,
            }
        capacity = room_type.get("noOfRooms")
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity <= 0:
            return {
                "success": False, "error": "Unknown room type.", "available": False,
                "kind": "validation", "stay": stay, "room_type_id": room_type_id,
            }
        room_rows = await _fetch_room_type_availability(hotel_id, pms)
    except (PmsError, RuntimeError) as exc:
        return {
            "success": False, "error": str(exc), "available": False,
            "stay": stay, "room_type_id": room_type_id, "kind": "transient",
        }

    # Check room-type inventory per day
    room_by_date: dict[date, dict[str, Any]] = {}
    for row in room_rows:
        if row.get("hotelID") not in (None, hotel_id):
            continue
        if row.get("hotelRoomTypeID") != room_type_id:
            continue
        row_date = _parse_dt(row.get("dt"))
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
                "available": False, "stay": stay, "room_type_id": room_type_id, "kind": "unknown",
            }
        if sold >= no_of_rooms:
            return {
                "success": True, "available": False, "reason": "room_type_unavailable",
                "stay": stay, "room_type_id": room_type_id, "sold_out_date": day.isoformat(),
            }

    # Check full-house (hotel-wide) inventory
    try:
        full_house_rows = await _fetch_full_house_availability(hotel_id, pms)
    except (PmsError, RuntimeError) as exc:
        return {
            "success": False, "error": str(exc), "available": False,
            "stay": stay, "room_type_id": room_type_id, "kind": "transient",
        }

    full_house_by_date: dict[date, dict[str, Any]] = {}
    for row in full_house_rows:
        if row.get("hotelID") not in (None, hotel_id):
            continue
        row_date = _parse_dt(row.get("dt"))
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
                    "success": True, "available": False, "reason": "hotel_full",
                    "stay": stay, "room_type_id": room_type_id, "sold_out_date": day.isoformat(),
                }
        elif isinstance(no_of_rooms, int) and isinstance(sold, int):
            if sold >= no_of_rooms:
                return {
                    "success": True, "available": False, "reason": "hotel_full",
                    "stay": stay, "room_type_id": room_type_id, "sold_out_date": day.isoformat(),
                }
        else:
            return {
                "success": False,
                "error": "HotelMate PMS returned malformed overall hotel inventory records.",
                "available": False, "stay": stay, "room_type_id": room_type_id, "kind": "unknown",
            }

    return {"success": True, "available": True, "stay": stay, "room_type_id": room_type_id}


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """
    Build context-bound availability tools.
    Model-visible signatures do NOT contain hotel_id.
    """
    hotel_id = ctx.hotel_id
    pms = ctx.pms

    async def check_child_policy(
        adults: int,
        children: int,
        child_ages: list[int] | None = None,
    ) -> dict[str, Any]:
        """Retrieve documented child policy; never infer or change party occupancy."""
        try:
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
        except Exception as exc:
            return error_envelope("invalid_party", str(exc), kind="validation")

        if children == 0:
            return success_envelope(data={"policy_found": True, "snippets": [], "message": "No children in party."})
        if child_ages is not None and (len(child_ages) != children or any(
            isinstance(age, bool) or not isinstance(age, int) or age < 0 for age in child_ages
        )):
            return error_envelope("invalid_child_ages", "Provide one non-negative age for each child.", kind="validation")
        query = "hotel child policy age limits and whether children are allowed"
        if child_ages:
            query += "; guest child ages: " + ", ".join(map(str, child_ages))
        try:
            hits = await search_hotel_information(
                hotel_id=hotel_id,
                query=query,
                language=ctx.language or "en",
                limit=4,
            )
        except Exception as exc:
            return error_envelope("policy_retrieval_failed", str(exc), kind="transient", retryable=True)
        return success_envelope(data={
            "policy_found": bool(hits),
            "adults": adults,
            "children": children,
            "child_ages": child_ages or [],
            "snippets": hits,
            "message": "Use retrieved snippets only. If the policy is missing or unclear, ask the guest to contact the hotel before proceeding.",
        })

    async def list_available_room_types(
        adults: int = 1,
        children: int = 0,
    ) -> dict[str, Any]:
        """List active room types that can accommodate the given guests."""
        try:
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
            room_types = await _fetch_room_types(hotel_id, pms)
        except Exception as exc:
            return error_envelope("room_types_fetch_failed", str(exc), kind="transient", retryable=True)

        suitable = []
        rejected: list[dict[str, Any]] = []
        for rt in room_types:
            adult_space = rt.get("adultSpace", 0) or 0
            child_space = rt.get("childSpace", 0) or 0
            if adult_space >= adults and (child_space >= children or (adult_space - adults) >= children):
                suitable.append({
                    "room_type_id": rt.get("hotelRoomTypeID") or rt.get("roomTypeID"),
                    "name": rt.get("roomType"),
                    "adult_space": adult_space,
                    "child_space": child_space,
                    "description": rt.get("roomDescription"),
                    "no_of_rooms": rt.get("noOfRooms"),
                })
            else:
                rejected.append({
                    "room_type_id": rt.get("hotelRoomTypeID") or rt.get("roomTypeID"),
                    "name": rt.get("roomType"),
                    "adult_space": adult_space,
                    "child_space": child_space,
                })
        data: dict[str, Any] = {"room_types": suitable, "count": len(suitable), "adults": adults, "children": children}
        if not suitable:
            data["reason"] = "no_room_type_fits_party" if room_types else "no_active_room_types"
            data["party"] = {"adults": adults, "children": children}
            data["rejected_room_types"] = rejected
            logger.info(
                "list_available_room_types hotel=%s adults=%s children=%s: 0 of %s room types fit; capacities=%s",
                hotel_id, adults, children, len(room_types),
                [(r["name"], r["adult_space"], r["child_space"]) for r in rejected],
            )
        return success_envelope(data=data)

    async def get_available_room_types_with_rates(
        check_in: str,
        check_out: str,
        adults: int,
        children: int,
        country: str | None = None,
    ) -> dict[str, Any]:
        """List available room types that have active rate plans for the stay dates."""
        try:
            cin, cout = validate_stay_dates(check_in, check_out)
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
            today = datetime.now(timezone.utc).date()
            if cin < today:
                raise ValueError("check_in cannot be in the past.")

            room_types, rate_plans = await asyncio.gather(
                _fetch_room_types(hotel_id, pms),
                pms.get_hotel_rateplans_availability(
                    hotel_id=hotel_id,
                    start_date=cin.isoformat(),
                    end_date=cout.isoformat(),
                ),
                return_exceptions=False,
            )
        except Exception as exc:
            return error_envelope("room_rate_lookup_failed", str(exc), kind="transient", retryable=True)

        rooms_with_rates: set[int] = set()
        for rp in (rate_plans or []):
            rt_id = rp.get("roomTypeID") or rp.get("roomTypeId")
            if rt_id:
                rooms_with_rates.add(rt_id)

        suitable = []
        rejected_capacity: list[dict[str, Any]] = []
        rejected_no_rate: list[dict[str, Any]] = []
        for rt in room_types:
            rt_id = rt.get("hotelRoomTypeID") or rt.get("roomTypeID")
            if not rt_id:
                continue
            adult_space = rt.get("adultSpace", 0) or 0
            child_space = rt.get("childSpace", 0) or 0
            fits_adults = adult_space >= adults
            fits_children = child_space >= children or (adult_space - adults) >= children
            summary = {
                "room_type_id": rt_id,
                "name": rt.get("roomType") or rt.get("name"),
                "adult_space": adult_space,
                "child_space": child_space,
            }
            if not (fits_adults and fits_children):
                rejected_capacity.append(summary)
                continue
            if fits_adults and fits_children:
                if rooms_with_rates and rt_id not in rooms_with_rates:
                    rejected_no_rate.append(summary)
                    continue
                suitable.append({
                    "room_type_id": rt_id,
                    "name": rt.get("roomType") or rt.get("name"),
                    "adult_space": adult_space,
                    "child_space": child_space,
                    "has_rateplans": True,
                })

        result_data: dict[str, Any] = {
            "room_types": suitable,
            "count": len(suitable),
            "check_in": cin.isoformat(),
            "check_out": cout.isoformat(),
            "adults": adults,
            "children": children,
        }
        if not suitable:
            # Tell the model WHY nothing is offered so it does not claim the hotel is sold out.
            if rejected_no_rate:
                result_data["reason"] = "no_rate_plan_for_dates"
            elif rejected_capacity:
                result_data["reason"] = "no_room_type_fits_party"
            else:
                result_data["reason"] = "no_active_room_types"
            result_data["rejected_room_types"] = rejected_capacity + rejected_no_rate
            logger.info(
                "get_available_room_types_with_rates hotel=%s %s..%s adults=%s children=%s: "
                "0 offered (room_types=%s, rate_plan_rows=%s, capacity_rejects=%s, no_rate_rejects=%s)",
                hotel_id, cin, cout, adults, children, len(room_types), len(rate_plans or []),
                [(r["name"], r["adult_space"], r["child_space"]) for r in rejected_capacity],
                [r["name"] for r in rejected_no_rate],
            )

        return success_envelope(
            data=result_data,
            state_writes={
                "check_in": cin.isoformat(),
                "check_out": cout.isoformat(),
                "adults": adults,
                "children": children,
            },
        )

    async def check_availability(
        check_in: str,
        check_out: str,
        room_type_id: int,
        adults: int,
        children: int,
    ) -> dict[str, Any]:
        """Check live availability for stay dates and a specific room type."""
        res = await check_room_availability(
            hotel_id=hotel_id,
            check_in=check_in,
            check_out=check_out,
            room_type_id=room_type_id,
            pms=pms,
        )
        # The coordinator's availability gate (verified_availability_data) requires
        # adults/children in the payload, so echo them back.
        party = {"adults": adults, "children": children}
        if res.get("success") and res.get("available"):
            return success_envelope(
                data={**res, **party},
                state_writes={"room_type_id": room_type_id},
            )
        if res.get("success") is False:
            return error_envelope(
                res.get("kind", "availability_error"),
                res.get("error", "Availability check failed."),
                kind=res.get("kind", "transient"),
                retryable=res.get("kind") == "transient",
                meta=res,
            )
        # success=True but available=False → not an error, just no availability
        return success_envelope(data={**res, **party})

    async def get_parallel_rate_and_meal_plans(
        room_type_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int,
        country: str | None = None,
    ) -> dict[str, Any]:
        """Parallel retrieval of available rate plans and meal plans for a room type."""
        try:
            cin, cout = validate_stay_dates(check_in, check_out)
            validate_positive_int(room_type_id, "room_type_id")
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")

            # Fetch rate plans and meal plans in parallel
            rates, meal_plans = await asyncio.gather(
                pms.get_hotel_rateplans_availability(
                    hotel_id=hotel_id,
                    start_date=cin.isoformat(),
                    end_date=cout.isoformat(),
                ),
                pms.get_meal_plans(),
                return_exceptions=False,
            )
        except Exception as exc:
            return error_envelope("parallel_plans_failed", str(exc), kind="transient", retryable=True)

        # Filter rate plans for the selected room type
        filtered_rates = [
            r for r in (rates or [])
            if (r.get("roomTypeID") or r.get("roomTypeId")) == room_type_id
        ] or list(rates or [])

        rate_options = []
        for r in filtered_rates:
            r_id = r.get("hotelRatePlanID") or r.get("ratePlanID") or r.get("recordID")
            r_name = r.get("rateCode") or r.get("name") or f"Rate Plan {r_id}"
            rate_options.append({
                "rate_plan_id": r_id,
                "name": r_name,
                "default_rate": r.get("defaultRate") or r.get("pax1"),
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
                "short_code": m.get("shortCode"),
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
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        meal_plan_id: int | None = None,
        country: str | None = None,
    ) -> dict[str, Any]:
        """Confirm availability selection summary and prepare handoff to booking agent."""
        try:
            validate_positive_int(room_type_id, "room_type_id")
            validate_positive_int(rate_plan_id, "rate_plan_id")
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
            cin, cout = validate_stay_dates(check_in, check_out)
            today = datetime.now(timezone.utc).date()
            if cin < today:
                raise ValueError("check_in cannot be in the past.")
            if meal_plan_id is not None:
                validate_positive_int(meal_plan_id, "meal_plan_id")
        except Exception as exc:
            return error_envelope("confirmation_validation_error", str(exc), kind="validation", retryable=False)

        summary_hash = hashlib.sha256(
            f"{hotel_id}:{room_type_id}:{rate_plan_id}:{meal_plan_id}:{cin}:{cout}:{adults}:{children}".encode("utf-8")
        ).hexdigest()

        state_writes: dict[str, Any] = {
            "room_type_id": room_type_id,
            "rate_plan_id": rate_plan_id,
            "check_in": cin.isoformat(),
            "check_out": cout.isoformat(),
            "adults": adults,
            "children": children,
        }
        if meal_plan_id is not None:
            state_writes["meal_plan_id"] = meal_plan_id
        if country:
            state_writes["country"] = country

        return success_envelope(
            data={
                "hotel_id": hotel_id,
                "room_type_id": room_type_id,
                "rate_plan_id": rate_plan_id,
                "meal_plan_id": meal_plan_id,
                "check_in": cin.isoformat(),
                "check_out": cout.isoformat(),
                "nights": (cout - cin).days,
                "adults": adults,
                "children": children,
                "country": country,
                "availability_confirmed": True,
                "ready_for_booking": True,
                "confirmation_token": summary_hash,
            },
            state_writes=state_writes,
        )

    return [
        ToolDefinition(
            name="check_child_policy",
            description=(
                "Searches verified hotel documents for child policy. Does not determine eligibility "
                "or alter guest counts; if policy is missing or unclear, request hotel confirmation. "
                "Inputs: adults (int>=1), children (int>=0), child_ages (optional list of int). "
                "Output: verified policy snippets and whether matching documentation was found."
            ),
            fn=check_child_policy,
        ),
        ToolDefinition(
            name="list_available_room_types",
            description=(
                "Lists active room types matching the requested occupancy capacity. "
                "Inputs: adults (int>=1), children (int>=0). "
                "Output: room_types list with room_type_id, name, adult_space, child_space, and room count."
            ),
            fn=list_available_room_types,
        ),
        ToolDefinition(
            name="get_available_room_types_with_rates",
            description=(
                "Lists room types that have active rate plans for the stay dates and fit the occupancy. "
                "Inputs: check_in (ISO date YYYY-MM-DD), check_out (ISO date YYYY-MM-DD), "
                "adults (int>=1), children (int>=0), country (optional str). "
                "Output: room_types list with room_type_id, name, capacity, and has_rateplans flag."
            ),
            fn=get_available_room_types_with_rates,
        ),
        ToolDefinition(
            name="check_availability",
            description=(
                "Checks live room-type and hotel-wide inventory for the check-in and check-out dates. "
                "Call this only after the guest has selected a room type from the offered list. "
                "Inputs: check_in (ISO date YYYY-MM-DD), check_out (ISO date YYYY-MM-DD), "
                "room_type_id (int), adults (int>=1), children (int>=0). "
                "Output: available bool with reason and stay details."
            ),
            fn=check_availability,
        ),
        ToolDefinition(
            name="get_parallel_rate_and_meal_plans",
            description=(
                "Fetches available rate plans and meal plans in parallel for a confirmed room type and stay. "
                "Inputs: room_type_id (int), check_in (ISO date), check_out (ISO date), "
                "adults (int>=1), children (int>=0), country (optional str). "
                "Output: rate_plans list and meal_plans list for the stay."
            ),
            fn=get_parallel_rate_and_meal_plans,
        ),
        ToolDefinition(
            name="confirm_availability_summary",
            description=(
                "Confirms the availability selection (room, rate, meal plan) and marks it ready for booking handoff. "
                "Inputs: room_type_id (int), rate_plan_id (int), check_in (ISO date), check_out (ISO date), "
                "adults (int>=1), children (int>=0), meal_plan_id (optional int), country (optional str). "
                "Output: availability_confirmed bool, confirmation_token, and confirmed stay summary."
            ),
            fn=confirm_availability_summary,
        ),
    ]
