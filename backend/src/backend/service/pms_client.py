"""
Centralized PMS HTTP client for HotelMate PMS API.
Consumes endpoints documented in swagger.json with typed error handling and consistent headers.
"""

from typing import Any, Mapping
import httpx

from backend.config import PMS_ACCESS_TOKEN, PMS_API_BASE_URL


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
        msg = f"HotelMate PMS request failed with HTTP {status_code}."
        if detail:
            msg += f" Details: {detail}"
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
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                response = await client.get(url, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise PmsTimeout() from exc
        except httpx.RequestError as exc:
            raise PmsUnavailable(f"Network error contacting HotelMate PMS: {exc}") from exc

        if not response.is_success:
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
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                response = await client.post(url, headers=headers, json=json_data, params=params)
        except httpx.TimeoutException as exc:
            raise PmsTimeout() from exc
        except httpx.RequestError as exc:
            raise PmsUnavailable(f"Network error contacting HotelMate PMS: {exc}") from exc

        if not response.is_success:
            raise PmsHttpError(response.status_code, response.text[:200])

        try:
            return response.json()
        except ValueError as exc:
            raise PmsBadPayload("HotelMate PMS response was not valid JSON.") from exc


# Default global instance
default_pms_client = PmsClient()
