"""Caches and startup registries for helpers (D-32, D-44, D-115, D-120)."""

import time
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from typing import Any

from backend.helpers.models import (
    CountryInfo,
    HelperError,
    HotelProfile,
    MealPlan,
    RoomType,
)


class SessionStaticCache:
    """Session-only cache for static hotel data (D-32, D-44).

    Never stores availability, rate plans, or prices.
    """

    def __init__(self, max_sessions: int = 1024):
        self._max_sessions = max_sessions
        self._store: OrderedDict[tuple[int, str], dict[str, Any]] = OrderedDict()

    def _bucket(self, hotel_id: int, session_id: str) -> dict[str, Any]:
        key = (hotel_id, session_id)
        if key not in self._store:
            self._store[key] = {}
            while len(self._store) > self._max_sessions:
                self._store.popitem(last=False)
        else:
            self._store.move_to_end(key)
        return self._store[key]

    def get_profile(self, hotel_id: int, session_id: str) -> HotelProfile | None:
        return self._store.get((hotel_id, session_id), {}).get("profile")

    def set_profile(self, hotel_id: int, session_id: str, profile: HotelProfile) -> None:
        self._bucket(hotel_id, session_id)["profile"] = profile

    def get_room_types(self, hotel_id: int, session_id: str) -> tuple[RoomType, ...] | None:
        return self._store.get((hotel_id, session_id), {}).get("room_types")

    def set_room_types(
        self, hotel_id: int, session_id: str, room_types: tuple[RoomType, ...]
    ) -> None:
        self._bucket(hotel_id, session_id)["room_types"] = room_types

    def get_meal_plans(self, hotel_id: int, session_id: str) -> tuple[MealPlan, ...] | None:
        return self._store.get((hotel_id, session_id), {}).get("meal_plans")

    def set_meal_plans(
        self, hotel_id: int, session_id: str, meal_plans: tuple[MealPlan, ...]
    ) -> None:
        self._bucket(hotel_id, session_id)["meal_plans"] = meal_plans

    def clear_session(self, hotel_id: int, session_id: str) -> None:
        self._store.pop((hotel_id, session_id), None)


class CountryCache:
    """Short-lived platform cache for countries-active-for-sale (avoids 429)."""

    def __init__(self, ttl_seconds: float = 3600.0):
        self._ttl = ttl_seconds
        self._countries: tuple[CountryInfo, ...] | None = None
        self._expires_at: float = 0.0

    def get(self) -> tuple[CountryInfo, ...] | None:
        if self._countries is not None and time.monotonic() < self._expires_at:
            return self._countries
        return None

    def set(self, countries: tuple[CountryInfo, ...]) -> None:
        self._countries = countries
        self._expires_at = time.monotonic() + self._ttl


class StatusCodeRegistry:
    """Reads `GET /api/reservation/status-codes` at startup (D-115, D-120).

    Blocks booking if Tentative or Paid status names/IDs are missing.
    """

    def __init__(self) -> None:
        self._by_key: dict[str, tuple[int, str]] = {}

    def load(self, rows: Iterable[Mapping[str, Any]]) -> None:
        parsed: dict[str, tuple[int, str]] = {}
        for row in rows:
            raw_id = (
                row.get("reservationStatusID")
                or row.get("reservationStatusId")
                or row.get("statusId")
                or row.get("id")
            )
            raw_name = (
                row.get("reservationStatus")
                or row.get("statusName")
                or row.get("status")
                or row.get("name")
            )
            if raw_id is None or not isinstance(raw_name, str) or not raw_name.strip():
                continue
            name = raw_name.strip()
            parsed[name.casefold()] = (int(raw_id), name)
        self._by_key = parsed

    @property
    def is_ready(self) -> bool:
        return "tentative" in self._by_key and "paid" in self._by_key

    def require_status(self, canonical_name: str) -> tuple[int, str]:
        entry = self._by_key.get(canonical_name.strip().casefold())
        if entry is None:
            raise HelperError(
                f"PMS status code '{canonical_name}' is missing; booking is blocked (D-115)",
                code="MISSING_STATUS_CODE",
            )
        return entry

    def require_booking_ready(self) -> None:
        self.require_status("Tentative")
        self.require_status("Paid")
