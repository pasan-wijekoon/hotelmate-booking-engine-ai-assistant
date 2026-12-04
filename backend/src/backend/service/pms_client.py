"""
Centralized PMS HTTP client for HotelMate PMS API.
Consumes endpoints documented in swagger.json with typed error handling and consistent headers.
"""

import asyncio
import logging
import time
from datetime import date
from typing import Any, Mapping

import httpx

from backend.config import PMS_ACCESS_TOKEN, PMS_API_BASE_URL

logger = logging.getLogger(__name__)

# Room types and meal plans change rarely; a short cache avoids refetching them on every turn.
_STATIC_DATA_TTL_SECONDS = 60.0

_LIST_WRAPPER_KEYS = ("items", "data", "result", "results", "value", "$values")


def _as_list(payload: Any) -> list[dict[str, Any]]:
    """Return a list payload, unwrapping common {"items": [...]}-style envelopes."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in _LIST_WRAPPER_KEYS:
            if isinstance(payload.get(key), list):
                return payload[key]
        logger.warning("PMS returned an object instead of a list (keys=%s).", sorted(payload)[:10])
    return []


def _as_list_strict(payload: Any) -> list[dict[str, Any]]:
    """Unwrap list responses without turning malformed payloads into business answers."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in _LIST_WRAPPER_KEYS:
            if isinstance(payload.get(key), list):
                return payload[key]
    raise PmsBadPayload()


class PmsError(RuntimeError):
    """Base exception for all PMS-related failures."""

    def __init__(self, message: str, code: str = "pms_error"):
        super().__init__(message)
        self.code = code
        self.message = message


class PmsUnavailable(PmsError):
    def __init__(self, message: str = "Unable to connect to HotelMate PMS."):
        super().__init__(message, code="pms_unavailable")


class PmsTimeout(PmsError):
    def __init__(self, message: str = "HotelMate PMS request timed out."):
        super().__init__(message, code="pms_timeout")


class PmsHttpError(PmsError):
    def __init__(self, status_code: int, detail: str = ""):
        self.status_code = status_code
        self.detail = detail.strip()[:2000]
        msg = f"HotelMate PMS request failed with HTTP {status_code}."
        code = "not_found" if status_code == 404 else f"pms_http_{status_code}"
        super().__init__(msg, code=code)


class PmsBadPayload(PmsError):
    def __init__(self, message: str = "HotelMate PMS returned an unexpected or malformed payload."):
        super().__init__(message, code="pms_bad_payload")


class PmsClient:
    """Shared asynchronous client for HotelMate PMS."""

    def __init__(
        self,
        base_url: str | None = None,
        access_token: str | None = None,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.base_url = (base_url or PMS_API_BASE_URL or "").rstrip("/")
        self.access_token = (access_token or PMS_ACCESS_TOKEN or "").strip()
        self.timeout = timeout
        self.transport = transport
        self._client: httpx.AsyncClient | None = None
        self._client_loop: asyncio.AbstractEventLoop | None = None
        self._cache: dict[Any, tuple[float, Any]] = {}
        self._inflight: dict[Any, asyncio.Task[Any]] = {}

    def _http_client(self) -> httpx.AsyncClient:
        """Reuse one keep-alive client so each PMS call skips the TCP/TLS handshake.

        A client is bound to the event loop it was created on, so a new one is created if
        the loop changed (e.g. separate test loops).
        """
        loop = asyncio.get_running_loop()
        if self._client is None or self._client.is_closed or self._client_loop is not loop:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout, connect=min(5.0, self.timeout)),
                transport=self.transport,
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=30.0),
            )
            self._client_loop = loop
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    def _cached(self, key: Any, ttl: float) -> Any | None:
        entry = self._cache.get(key)
        if entry is not None and entry[0] > time.monotonic():
            return entry[1]
        return None

    def _store(self, key: Any, ttl: float, value: Any) -> Any:
        self._cache[key] = (time.monotonic() + ttl, value)
        return value

    async def _coalesce_get(self, key: Any, operation):
        cached = self._cached(key, 45.0)
        if cached is not None:
            return cached
        task = self._inflight.get(key)
        if task is None:
            task = asyncio.create_task(operation())
            self._inflight[key] = task
        try:
            value = await task
        finally:
            if self._inflight.get(key) is task:
                self._inflight.pop(key, None)
        return self._store(key, 45.0, value)

    def _headers(self) -> dict[str, str]:
        if not self.base_url:
            raise PmsUnavailable("HotelMate PMS base URL is not configured.")
        if not self.access_token:
            raise PmsUnavailable("HotelMate PMS access token is not configured.")
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.access_token}",
        }

    async def get_json(
        self,
        path: str,
        params: Mapping[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}" if path.startswith("/") else f"{self.base_url}/{path}"
        headers = self._headers()
        try:
            client = self._http_client()
            response = await client.get(url, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise PmsTimeout() from exc
        except httpx.RequestError as exc:
            raise PmsUnavailable(f"Network error contacting HotelMate PMS: {exc}") from exc

        if not response.is_success:
            logger.warning(
                "PMS HTTP %s for %s: %s",
                response.status_code,
                url,
                response.text[:2000],
            )
            raise PmsHttpError(response.status_code, response.text[:200])

        try:
            return response.json()
        except ValueError as exc:
            raise PmsBadPayload("HotelMate PMS response was not valid JSON.") from exc

    async def post_json(
        self,
        path: str,
        json_data: Any = None,
        params: Mapping[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}" if path.startswith("/") else f"{self.base_url}/{path}"
        headers = self._headers()
        headers["Content-Type"] = "application/json"
        try:
            client = self._http_client()
            response = await client.post(url, headers=headers, json=json_data, params=params)
        except httpx.TimeoutException as exc:
            raise PmsTimeout() from exc
        except httpx.RequestError as exc:
            raise PmsUnavailable(f"Network error contacting HotelMate PMS: {exc}") from exc

        if not response.is_success:
            logger.warning(
                "PMS HTTP %s for %s: %s",
                response.status_code,
                url,
                response.text[:2000],
            )
            raise PmsHttpError(response.status_code, response.text[:200])

        try:
            return response.json()
        except ValueError as exc:
            if not response.text.strip():
                return {}
            raise PmsBadPayload("HotelMate PMS response was not valid JSON.") from exc

    async def patch_json(
        self,
        path: str,
        json_data: Any = None,
        params: Mapping[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}" if path.startswith("/") else f"{self.base_url}/{path}"
        headers = self._headers()
        headers["Content-Type"] = "application/json"
        try:
            client = self._http_client()
            response = await client.patch(url, headers=headers, json=json_data, params=params)
        except httpx.TimeoutException as exc:
            raise PmsTimeout() from exc
        except httpx.RequestError as exc:
            raise PmsUnavailable(f"Network error contacting HotelMate PMS: {exc}") from exc

        if not response.is_success:
            logger.warning(
                "PMS HTTP %s for %s: %s",
                response.status_code,
                url,
                response.text[:2000],
            )
            raise PmsHttpError(response.status_code, response.text[:200])

        try:
            return response.json()
        except ValueError as exc:
            if not response.text.strip():
                return {}
            raise PmsBadPayload("HotelMate PMS response was not valid JSON.") from exc

    async def put_json(
        self,
        path: str,
        json_data: Any = None,
        params: Mapping[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}" if path.startswith("/") else f"{self.base_url}/{path}"
        headers = self._headers()
        headers["Content-Type"] = "application/json"
        try:
            client = self._http_client()
            response = await client.put(url, headers=headers, json=json_data, params=params)
        except httpx.TimeoutException as exc:
            raise PmsTimeout() from exc
        except httpx.RequestError as exc:
            raise PmsUnavailable(f"Network error contacting HotelMate PMS: {exc}") from exc

        if not response.is_success:
            logger.warning(
                "PMS HTTP %s for %s: %s",
                response.status_code,
                url,
                response.text[:2000],
            )
            raise PmsHttpError(response.status_code, response.text[:200])

        try:
            return response.json()
        except ValueError as exc:
            if not response.text.strip():
                return {}
            raise PmsBadPayload("HotelMate PMS response was not valid JSON.") from exc

    # Typed helpers mapped to Swagger endpoints
    async def get_room_type_availability(self, hotel_id: int) -> list[dict[str, Any]]:
        """GET /api/ibe/room-type-availability"""
        res = await self.get_json("/api/ibe/room-type-availability", params={"hotelId": hotel_id})
        return _as_list(res)

    async def get_hotel_room_types(
        self, hotel_id: int, is_cm_active: bool | None = None
    ) -> list[dict[str, Any]]:
        """GET /api/hotelroomtype/hotel/{hotelId}?isCmActive=

        When the unfiltered call returns nothing, retry with the documented isCmActive
        query flag (true, then false) in case the PMS applies a default filter.
        """
        cache_key = ("room_types", hotel_id, is_cm_active)
        cached = self._cached(cache_key, _STATIC_DATA_TTL_SECONDS)
        if cached is not None:
            return cached
        negative_key = ("room_types_empty", hotel_id)
        if is_cm_active is None and self._cached(negative_key, _STATIC_DATA_TTL_SECONDS) is not None:
            return []
        path = f"/api/hotelroomtype/hotel/{hotel_id}"
        if is_cm_active is not None:
            rooms = _as_list(await self.get_json(path, params={"isCmActive": str(is_cm_active).lower()}))
            return self._store(cache_key, _STATIC_DATA_TTL_SECONDS, rooms) if rooms else rooms
        rooms = _as_list(await self.get_json(path))
        if rooms:
            return self._store(cache_key, _STATIC_DATA_TTL_SECONDS, rooms)
        for flag in (True, False):
            rooms = _as_list(await self.get_json(path, params={"isCmActive": str(flag).lower()}))
            if rooms:
                logger.info("Hotel %s room types only returned with isCmActive=%s.", hotel_id, flag)
                return self._store(cache_key, _STATIC_DATA_TTL_SECONDS, rooms)
        logger.warning("PMS returned no room types for hotel %s (also tried isCmActive=true/false).", hotel_id)
        self._store(negative_key, _STATIC_DATA_TTL_SECONDS, True)
        return []

    async def get_hotel_rateplans_availability(
        self,
        hotel_id: int,
        start_date: str,
        end_date: str,
        rate_code_id: int | None = None,
        currency_code: str | None = None,
    ) -> list[dict[str, Any]]:
        """GET /api/hotelrateplans/availability/{hotelId}"""
        key = (
            "rateplan_availability",
            hotel_id,
            start_date,
            end_date,
            rate_code_id,
            currency_code,
        )
        cached = self._cached(key, 45.0)
        if cached is not None:
            return cached

        async def operation():
            return await self._fetch_hotel_rateplans_availability(
                hotel_id,
                start_date,
                end_date,
                rate_code_id,
                currency_code,
            )

        return await self._coalesce_get(key, operation)

    async def _fetch_hotel_rateplans_availability(
        self,
        hotel_id: int,
        start_date: str,
        end_date: str,
        rate_code_id: int | None,
        currency_code: str | None,
    ) -> list[dict[str, Any]]:
        def date_time(value: str) -> str:
            if len(value) == 10:
                return f"{date.fromisoformat(value).isoformat()}T00:00:00"
            return value

        params: dict[str, Any] = {
            "startDate": date_time(start_date),
            "endDate": date_time(end_date),
        }
        if rate_code_id is not None:
            params["rateCodeId"] = rate_code_id
        if currency_code:
            params["currencyCode"] = currency_code
        res = await self.get_json(f"/api/hotelrateplans/availability/{hotel_id}", params=params)
        if isinstance(res, dict) and any(
            key in res for key in ("hotelRatePlanID", "ratePlanID", "ratePlanId")
        ):
            room_rows = [res]
        else:
            room_rows = _as_list(res)

        flat_rows: list[dict[str, Any]] = []
        for room_row in room_rows:
            hotel_rates = room_row.get("hotelRates")
            if not isinstance(hotel_rates, list):
                if any(
                    key in room_row
                    for key in ("hotelRatePlanID", "ratePlanID", "ratePlanId")
                ):
                    flat_rows.append(dict(room_row))
                continue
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
                flat_rows.append(flat)

        if flat_rows:
            try:
                plans = await self.get_hotel_rate_plans(hotel_id)
            except PmsError:
                plans = []
            title_by_id: dict[int, str] = {}
            meal_by_id: dict[int, int] = {}
            for plan in plans:
                plan_id = plan.get("hotelRatePlanID", plan.get("ratePlanID", plan.get("ratePlanId")))
                title = plan.get("title") or plan.get("ratePlan") or plan.get("ratePlanName") or plan.get("name")
                meal_id = plan.get("mealPlanID", plan.get("mealPlanId"))
                if isinstance(plan_id, int) and not isinstance(plan_id, bool):
                    if isinstance(title, str) and title.strip():
                        title_by_id[plan_id] = title.strip()
                    if isinstance(meal_id, int) and not isinstance(meal_id, bool):
                        meal_by_id[plan_id] = meal_id
            for row in flat_rows:
                plan_id = row.get("hotelRatePlanID", row.get("ratePlanID", row.get("ratePlanId")))
                if isinstance(plan_id, int) and plan_id in title_by_id:
                    row.setdefault("title", title_by_id[plan_id])
                    row.setdefault("ratePlanName", title_by_id[plan_id])
                if isinstance(plan_id, int) and plan_id in meal_by_id:
                    row.setdefault("mealPlanId", meal_by_id[plan_id])

        return flat_rows

    async def get_hotel_rate_plans(self, hotel_id: int) -> list[dict[str, Any]]:
        """GET /api/hotelrateplans/hotel/{hotelId}"""
        key = ("hotel_rate_plans", hotel_id)
        cached = self._cached(key, _STATIC_DATA_TTL_SECONDS)
        if cached is not None:
            return cached
        res = await self.get_json(f"/api/hotelrateplans/hotel/{hotel_id}")
        if isinstance(res, dict) and any(
            name in res for name in ("hotelRatePlanID", "ratePlanID", "ratePlanId")
        ):
            plans = [res]
        else:
            plans = _as_list_strict(res)
        return self._store(key, _STATIC_DATA_TTL_SECONDS, plans) if plans else plans

    async def get_available_rooms(
        self,
        hotel_id: int,
        room_type_id: int,
        check_in: str,
        check_out: str,
    ) -> list[dict[str, Any]]:
        """GET /api/roomtype/available-rooms"""
        def date_time(value: str) -> str:
            if len(value) == 10:
                return f"{date.fromisoformat(value).isoformat()}T00:00:00"
            return value

        params = {
            "hotelId": hotel_id,
            "hotelRoomTypeId": room_type_id,
            "checkInDate": date_time(check_in),
            "checkOutDate": date_time(check_out),
        }
        res = await self.get_json("/api/roomtype/available-rooms", params=params)
        return _as_list_strict(res)

    async def get_hotel_meal_allocations(self, hotel_id: int) -> list[dict[str, Any]]:
        """GET /api/hotelmealallocation/by-hotel/{hotelId}"""
        res = await self.get_json(f"/api/hotelmealallocation/by-hotel/{hotel_id}")
        if isinstance(res, list):
            return res
        if isinstance(res, dict):
            return [res]
        return []

    async def get_meal_plans(self) -> list[dict[str, Any]]:
        """GET /api/mealplan"""
        cached = self._cached("meal_plans", _STATIC_DATA_TTL_SECONDS)
        if cached is not None:
            return cached
        res = await self.get_json("/api/mealplan")
        plans = _as_list_strict(res)
        return self._store("meal_plans", _STATIC_DATA_TTL_SECONDS, plans) if plans else plans

    async def get_meal_plan_detail(self, meal_plan_id: int) -> dict[str, Any]:
        """GET /api/mealplan/{mealPlanId}"""
        res = await self.get_json(f"/api/mealplan/{meal_plan_id}")
        return res if isinstance(res, dict) else {}

    async def get_packages(self, hotel_id: int, package_type: str | None = None) -> list[dict[str, Any]]:
        """GET /api/package"""
        params: dict[str, Any] = {"hotelId": hotel_id}
        if package_type:
            params["packageType"] = package_type
        res = await self.get_json("/api/package", params=params)
        return res if isinstance(res, list) else []

    async def get_hotel_ipg(self, hotel_id: int) -> list[dict[str, Any]]:
        """GET /api/hotelipg/by-hotel/{hotelId}"""
        try:
            res = await self.get_json(f"/api/hotelipg/by-hotel/{hotel_id}")
            if isinstance(res, list):
                return res
            if isinstance(res, dict):
                return [res]
        except Exception:
            pass
        # Fallback to /api/hotelipg?hotelId=
        res = await self.get_json("/api/hotelipg", params={"hotelId": hotel_id})
        if isinstance(res, list):
            return res
        if isinstance(res, dict):
            for key in ("data", "result", "items", "hotelIPGs"):
                if isinstance(res.get(key), list):
                    return res[key]
            return [res]
        return []

    async def update_reservation_status(self, reservation_id: int, status: str) -> dict[str, Any]:
        """PATCH /api/reservation/{reservationId}/status"""
        res = await self.patch_json(f"/api/reservation/{reservation_id}/status", json_data=status)
        return res if isinstance(res, dict) else {}

    async def send_simple_email(
        self,
        to_email: str,
        subject: str,
        body: str,
        is_html: bool = True,
    ) -> dict[str, Any]:
        """POST /api/email/send-simple"""
        params = {
            "toEmail": to_email,
            "subject": subject,
            "body": body,
            "isHtml": is_html,
        }
        res = await self.post_json("/api/email/send-simple", params=params)
        return res if isinstance(res, dict) else {}


# Default global instance
default_pms_client = PmsClient()
