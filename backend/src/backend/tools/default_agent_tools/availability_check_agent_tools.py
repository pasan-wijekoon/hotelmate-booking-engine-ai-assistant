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

_CALENDAR_CACHE: dict[int, tuple[float, list[dict[str, Any]], list[dict[str, Any]]]] = {}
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
    if hotel_id in _CALENDAR_CACHE:
        cached_time, cached_room, _ = _CALENDAR_CACHE[hotel_id]
        if now - cached_time < _CACHE_TTL_SECONDS:
            return cached_room

    payload = await pms.get_json("/api/ibe/room-type-availability", params={"hotelId": hotel_id})
    if isinstance(payload, dict):
        payload = payload.get("items") or payload.get("data") or []
    if not isinstance(payload, list):
        raise PmsError("PMS returned invalid room-type availability list.")
    return payload


async def fetch_full_house_availability(hotel_id: int, pms: PmsClient = default_pms_client) -> list[dict[str, Any]]:
    """Fetch hotel-wide inventory from GET /api/ibe/full-house-availability?hotelId={hotelId}."""
    validate_positive_int(hotel_id, "hotel_id")
    now = datetime.now(timezone.utc).timestamp()
    if hotel_id in _CALENDAR_CACHE:
        cached_time, _, cached_house = _CALENDAR_CACHE[hotel_id]
        if now - cached_time < _CACHE_TTL_SECONDS:
            return cached_house

    payload = await pms.get_json("/api/ibe/full-house-availability", params={"hotelId": hotel_id})
    if isinstance(payload, dict):
        payload = payload.get("items") or payload.get("data") or []
    if not isinstance(payload, list):
        raise PmsError("PMS returned invalid full-house availability list.")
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
        )
        if res.get("success"):
            return success_envelope(data=res)
        return error_envelope(res.get("reason", "availability_error"), res.get("error", "Unavailable"), meta=res)

    return [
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
        return {"success": False, "error": str(exc), "available": False}

    occupied = _occupied_dates(check_in_date, check_out_date)
    stay = {
        "check_in": check_in_date.isoformat(),
        "check_out": check_out_date.isoformat(),
        "nights": len(occupied),
    }

    try:
        room_rows = await fetch_room_type_availability(hotel_id)
    except (PmsError, RuntimeError, ValueError) as exc:
        return {
            "success": False,
            "error": str(exc),
            "available": False,
            "stay": stay,
            "room_type_id": room_type_id,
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

    missing_room_dates = [day.isoformat() for day in occupied if day not in room_by_date]
    if missing_room_dates:
        return {
            "success": False,
            "error": "The hotel has not published room inventory for all requested dates.",
            "available": False,
            "stay": stay,
            "room_type_id": room_type_id,
            "missing_dates": missing_room_dates,
        }

    for day in occupied:
        record = room_by_date[day]
        no_of_rooms = record.get("noOfRooms")
        sold = record.get("sold")
        if not isinstance(no_of_rooms, int) or not isinstance(sold, int):
            return {
                "success": False,
                "error": "HotelMate PMS returned malformed room inventory records.",
                "available": False,
                "stay": stay,
                "room_type_id": room_type_id,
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
        full_house_rows = await fetch_full_house_availability(hotel_id)
    except (PmsError, RuntimeError, ValueError) as exc:
        return {
            "success": False,
            "error": str(exc),
            "available": False,
            "stay": stay,
            "room_type_id": room_type_id,
        }

    full_house_by_date: dict[date, dict[str, Any]] = {}
    for row in full_house_rows:
        if row.get("hotelID") not in (None, hotel_id):
            continue
        row_date = _payload_dt(row.get("dt"))
        if row_date is not None:
            full_house_by_date[row_date] = row

    missing_full_house_dates = [day.isoformat() for day in occupied if day not in full_house_by_date]
    if missing_full_house_dates:
        return {
            "success": False,
            "error": "The hotel has not published overall hotel inventory for all requested dates.",
            "available": False,
            "stay": stay,
            "room_type_id": room_type_id,
            "missing_dates": missing_full_house_dates,
        }

    for day in occupied:
        record = full_house_by_date[day]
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
            }

    return {
        "success": True,
        "available": True,
        "stay": stay,
        "room_type_id": room_type_id,
    }
