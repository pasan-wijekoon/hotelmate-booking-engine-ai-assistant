from datetime import date, datetime, timezone
from typing import Any

import httpx

from backend.config import PMS_ACCESS_TOKEN, PMS_API_BASE_URL


class PMSAvailabilityError(RuntimeError):
    pass


def _parse_stay_date(value: str, field_name: str) -> date:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required.")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = date.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError(f"{field_name} must be an ISO date (YYYY-MM-DD).") from exc
    return parsed.date() if isinstance(parsed, datetime) else parsed


def _validate_stay(hotel_id: int, room_type_id: int, check_in: str, check_out: str) -> tuple[date, date]:
    if hotel_id <= 0:
        raise ValueError("hotel_id must be positive.")
    if room_type_id <= 0:
        raise ValueError("room_type_id must be positive.")

    check_in_date = _parse_stay_date(check_in, "check_in")
    check_out_date = _parse_stay_date(check_out, "check_out")
    if check_out_date <= check_in_date:
        raise ValueError("check_out must be after check_in.")

    today = datetime.now(timezone.utc).date()
    if check_in_date < today:
        raise ValueError("check_in cannot be in the past.")
    return check_in_date, check_out_date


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


async def _fetch_ibe_availability(path: str, hotel_id: int) -> list[dict[str, Any]]:
    if not PMS_API_BASE_URL:
        raise PMSAvailabilityError("HotelMate PMS base URL is not configured.")
    if not PMS_ACCESS_TOKEN:
        raise PMSAvailabilityError("HotelMate PMS access token is not configured.")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{PMS_API_BASE_URL}{path}",
                params={"hotelId": hotel_id},
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {PMS_ACCESS_TOKEN}",
                },
            )
    except httpx.RequestError as exc:
        raise PMSAvailabilityError("Unable to connect to the HotelMate PMS.") from exc

    if not response.is_success:
        raise PMSAvailabilityError(
            f"HotelMate PMS availability lookup failed with HTTP {response.status_code}."
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise PMSAvailabilityError("HotelMate PMS returned invalid availability JSON.") from exc
    if not isinstance(payload, list):
        raise PMSAvailabilityError("HotelMate PMS returned an invalid availability list.")
    if not all(isinstance(item, dict) for item in payload):
        raise PMSAvailabilityError("HotelMate PMS returned malformed availability data.")
    return payload


async def fetch_room_type_availability(hotel_id: int) -> list[dict[str, Any]]:
    """Fetch room-type inventory for one hotel from the PMS IBE endpoint."""
    if hotel_id <= 0:
        raise ValueError("hotel_id must be positive.")
    return await _fetch_ibe_availability("/api/ibe/room-type-availability", hotel_id)


async def fetch_full_house_availability(hotel_id: int) -> list[dict[str, Any]]:
    """Fetch hotel-wide inventory for one hotel from the PMS IBE endpoint."""
    if hotel_id <= 0:
        raise ValueError("hotel_id must be positive.")
    return await _fetch_ibe_availability("/api/ibe/full-house-availability", hotel_id)


async def check_room_availability(
    hotel_id: int,
    check_in: str,
    check_out: str,
    room_type_id: int,
) -> dict[str, Any]:
    """
    Check a room type first, then confirm hotel-wide availability for the stay.

    Both PMS endpoints are called with hotelId only. Stay dates and the room-type
    ID are filtered locally from the returned IBE records.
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
    except (PMSAvailabilityError, ValueError) as exc:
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
            "error": "Room-type availability data is missing for one or more stay dates.",
            "available": False,
            "stay": stay,
            "room_type_id": room_type_id,
            "missing_dates": missing_room_dates,
        }

    unavailable_room_dates: list[str] = []
    daily_room_availability: list[dict[str, Any]] = []
    for day in occupied:
        row = room_by_date[day]
        no_of_rooms = row.get("noOfRooms")
        sold = row.get("sold")
        if (
            not isinstance(no_of_rooms, int)
            or isinstance(no_of_rooms, bool)
            or not isinstance(sold, int)
            or isinstance(sold, bool)
        ):
            return {
                "success": False,
                "error": f"Invalid room-type availability inventory for {day.isoformat()}.",
                "available": False,
                "stay": stay,
                "room_type_id": room_type_id,
            }
        available_count = max(0, no_of_rooms - sold)
        if available_count < 1:
            unavailable_room_dates.append(day.isoformat())
        daily_room_availability.append(
            {
                "date": day.isoformat(),
                "no_of_rooms": no_of_rooms,
                "sold": sold,
                "available": available_count,
            }
        )

    if unavailable_room_dates:
        return {
            "success": True,
            "available": False,
            "reason": "room_type_unavailable",
            "stay": stay,
            "room_type_id": room_type_id,
            "unavailable_dates": unavailable_room_dates,
            "room_type_availability": daily_room_availability,
        }

    try:
        full_rows = await fetch_full_house_availability(hotel_id)
    except (PMSAvailabilityError, ValueError) as exc:
        return {
            "success": False,
            "error": str(exc),
            "available": False,
            "stay": stay,
            "room_type_id": room_type_id,
            "room_type_availability": daily_room_availability,
        }

    full_by_date: dict[date, dict[str, Any]] = {}
    for row in full_rows:
        if row.get("hotelID") not in (None, hotel_id):
            continue
        row_date = _payload_dt(row.get("dt"))
        if row_date is not None:
            full_by_date[row_date] = row

    missing_full_dates = [day.isoformat() for day in occupied if day not in full_by_date]
    if missing_full_dates:
        return {
            "success": False,
            "error": "Full-house availability data is missing for one or more stay dates.",
            "available": False,
            "stay": stay,
            "room_type_id": room_type_id,
            "missing_dates": missing_full_dates,
            "room_type_availability": daily_room_availability,
        }

    unavailable_full_dates: list[str] = []
    daily_full_availability: list[dict[str, Any]] = []
    for day in occupied:
        row = full_by_date[day]
        no_of_rooms = row.get("noOfRooms")
        sold = row.get("sold")
        available = row.get("available")
        if (
            not isinstance(no_of_rooms, int)
            or isinstance(no_of_rooms, bool)
            or not isinstance(sold, int)
            or isinstance(sold, bool)
            or not isinstance(available, int)
            or isinstance(available, bool)
        ):
            return {
                "success": False,
                "error": f"Invalid full-house availability inventory for {day.isoformat()}.",
                "available": False,
                "stay": stay,
                "room_type_id": room_type_id,
            }
        if available < 1:
            unavailable_full_dates.append(day.isoformat())
        daily_full_availability.append(
            {
                "date": day.isoformat(),
                "no_of_rooms": no_of_rooms,
                "sold": sold,
                "available": available,
            }
        )

    if unavailable_full_dates:
        return {
            "success": True,
            "available": False,
            "reason": "full_house_unavailable",
            "stay": stay,
            "room_type_id": room_type_id,
            "unavailable_dates": unavailable_full_dates,
            "room_type_availability": daily_room_availability,
            "full_house_availability": daily_full_availability,
        }

    return {
        "success": True,
        "available": True,
        "stay": stay,
        "room_type_id": room_type_id,
        "room_type_availability": daily_room_availability,
        "full_house_availability": daily_full_availability,
    }