"""Service-level PMS authentication with env credentials and 401 retry (D-31)."""

import asyncio
import logging
from dataclasses import replace

from pydantic import SecretStr

from backend.core.config import Settings
from backend.core.context import (
    get_optional_platform_context,
    get_optional_session_context,
    platform_context,
)
from backend.gateway import (
    GatewayError,
    GatewayRequest,
    GatewayResponse,
    OutboundGateway,
    Scope,
)

logger = logging.getLogger(__name__)


class PmsAuthError(RuntimeError):
    """Raised when PMS service authentication fails or is misconfigured."""


def _login_endpoint(base_url: str, login_path: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith(("/api/auth/login", "/auth/login")):
        return clean
    if clean.endswith("/api"):
        return f"{clean}/auth/login"
    return f"{clean}{login_path}"


class PmsAuthenticator:
    """Manages PMS Bearer tokens from env credentials and retries once on 401."""

    def __init__(
        self,
        gateway: OutboundGateway,
        base_url: str,
        username: str,
        password: str | SecretStr,
        *,
        login_path: str = "/api/auth/login",
    ):
        self._gateway = gateway
        self._base_url = base_url.rstrip("/")
        self._username = username
        self._password = (
            password.get_secret_value()
            if isinstance(password, SecretStr)
            else password
        )
        self._login_url = _login_endpoint(self._base_url, login_path)
        self._token: str | None = None
        self._lock = asyncio.Lock()

    @property
    def is_configured(self) -> bool:
        return bool(self._base_url and self._username and self._password)

    def invalidate(self, token: str | None = None) -> None:
        """Clear cached token unconditionally or only if it matches `token`."""
        if token is None or self._token == token:
            self._token = None

    async def get_token(self, *, force_refresh: bool = False) -> str:
        """Return a cached Bearer token or authenticate against POST /api/auth/login."""
        if not force_refresh and self._token is not None:
            return self._token

        prior_token = self._token
        async with self._lock:
            # Another coroutine may have refreshed the token while we waited.
            if not force_refresh and self._token is not None:
                return self._token
            if force_refresh and self._token is not None and self._token != prior_token:
                return self._token

            if not self.is_configured:
                raise PmsAuthError(
                    "PMS authentication requires PMS_SERVICE_URL, "
                    "PMS_AUTH_USERNAME, and PMS_AUTH_PASSWORD"
                )

            token = await self._login()
            self._token = token
            return token

    async def _login(self) -> str:
        payload = {"userName": self._username, "password": self._password}
        session = get_optional_session_context()
        try:
            if session is not None:
                # Inside a guest session, OutboundGateway forbids Scope.PLATFORM;
                # retry_safe=True marks login as non-write so governed callers can
                # still refresh an expired service token transparently.
                request = GatewayRequest(
                    "POST",
                    self._login_url,
                    json=payload,
                    scope=Scope.SESSION,
                    retry_safe=True,
                )
                response = await self._gateway.send(request)
            else:
                request = GatewayRequest(
                    "POST",
                    self._login_url,
                    json=payload,
                    scope=Scope.PLATFORM,
                    retry_safe=True,
                )
                if get_optional_platform_context() is not None:
                    response = await self._gateway.send(request)
                else:
                    with platform_context("pms-auth"):
                        response = await self._gateway.send(request)
        except GatewayError as exc:
            raise PmsAuthError(f"PMS login gateway failure: {exc}") from exc

        if response.status_code >= 400:
            raise PmsAuthError(
                f"PMS login failed with HTTP {response.status_code}"
            )

        try:
            body = response.json()
        except (ValueError, TypeError) as exc:
            raise PmsAuthError("invalid PMS login JSON response") from exc

        token = body.get("accessToken") if isinstance(body, dict) else None
        if not isinstance(token, str) or not token:
            raise PmsAuthError("PMS login response missing accessToken")
        return token

    async def send_authenticated(
        self,
        request: GatewayRequest,
        *,
        max_auth_retries: int = 1,
    ) -> GatewayResponse:
        """Attach Bearer token and retry on 401 after refreshing credentials."""
        token = await self.get_token()
        response = await self._send_with_token(request, token)

        attempts = 0
        while response.status_code == 401 and attempts < max_auth_retries:
            attempts += 1
            logger.warning(
                "PMS returned 401 for %s %s; refreshing service token and retrying",
                request.method,
                request.url,
            )
            self.invalidate(token)
            token = await self.get_token(force_refresh=True)
            response = await self._send_with_token(request, token)

        return response

    async def _send_with_token(
        self, request: GatewayRequest, token: str
    ) -> GatewayResponse:
        headers = dict(request.headers)
        headers["Authorization"] = f"Bearer {token}"
        authed = replace(request, headers=headers)
        return await self._gateway.send(authed)


def build_pms_authenticator(
    gateway: OutboundGateway, settings: Settings
) -> PmsAuthenticator:
    """Create the process-wide PMS authenticator from application settings."""
    return PmsAuthenticator(
        gateway=gateway,
        base_url=settings.pms_base_url,
        username=settings.pms_auth_username,
        password=settings.pms_auth_password,
    )
