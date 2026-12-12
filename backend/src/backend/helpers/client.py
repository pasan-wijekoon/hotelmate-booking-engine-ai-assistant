"""Shared PMS helper execution client with auth, 401 retry, overrides, and caches."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from backend.authentication import PmsAuthenticator
from backend.core.context import (
    SessionContext,
    get_optional_session_context,
    get_session_context,
    platform_context,
)
from backend.gateway import (
    ActionGate,
    GatewayError,
    GatewayRequest,
    GatewayResponse,
    Helper,
    Scope,
)
from backend.helpers.cache import CountryCache, SessionStaticCache, StatusCodeRegistry
from backend.helpers.models import HelperError
from backend.helpers.overrides import (
    NoOpOverrideResolver,
    PmsOverrideResolver,
    render_template,
)

RagSearchFn = Callable[[int, str, str], Awaitable[list[dict[str, Any]]]]


class PmsHelperClient:
    """Coordinates all 18 default nano helpers over OutboundGateway + PmsAuthenticator."""

    def __init__(
        self,
        auth: PmsAuthenticator,
        gate: ActionGate,
        base_url: str,
        *,
        overrides: PmsOverrideResolver | None = None,
        static_cache: SessionStaticCache | None = None,
        country_cache: CountryCache | None = None,
        status_codes: StatusCodeRegistry | None = None,
        rag_search: RagSearchFn | None = None,
    ):
        self.auth = auth
        self.gate = gate
        self.base_url = base_url.rstrip("/")
        self.overrides: PmsOverrideResolver = overrides or NoOpOverrideResolver()
        self.static_cache = static_cache or SessionStaticCache()
        self.country_cache = country_cache or CountryCache()
        self.status_codes = status_codes or StatusCodeRegistry()
        self.rag_search = rag_search
        self._seen_payment_returns: set[tuple[int, str, str]] = set()

    def session(self) -> SessionContext:
        return get_session_context()

    def url(self, path: str) -> str:
        if path.startswith(("http://", "https://")):
            return path
        clean = path if path.startswith("/") else f"/{path}"
        return f"{self.base_url}{clean}"

    async def load_status_codes(self) -> StatusCodeRegistry:
        """Fetch reservation status codes at startup (D-115, D-120)."""
        req = GatewayRequest(
            "GET",
            self.url("/api/reservation/status-codes"),
            scope=Scope.PLATFORM,
        )
        if get_optional_session_context() is None:
            with platform_context("startup-status-codes"):
                resp = await self.auth.send_authenticated(req)
        else:
            resp = await self.auth.send_authenticated(
                GatewayRequest("GET", self.url("/api/reservation/status-codes"), scope=Scope.SESSION)
            )
        if resp.status_code >= 400:
            raise HelperError(
                f"failed to load reservation status codes (HTTP {resp.status_code})",
                code="STATUS_CODES_ERROR",
                status_code=resp.status_code,
            )
        rows = resp.json()
        self.status_codes.load(rows if isinstance(rows, list) else [])
        return self.status_codes

    async def send(
        self,
        helper: Helper,
        method: str,
        path: str,
        *,
        path_params: Mapping[str, object] | None = None,
        params: Mapping[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
        json_body: Any = None,
        inject_query: tuple[str, ...] = (),
        inject_body: tuple[str, ...] = (),
        retry_safe: bool | None = None,
        scope: Scope = Scope.SESSION,
    ) -> GatewayResponse:
        context = get_optional_session_context()
        final_method = method.upper()
        final_path = path
        final_params = dict(params or {})
        final_body = json_body

        if context is not None:
            override = await self.overrides.resolve(context.hotel_id, helper)
            if override is not None and override.enabled:
                variables: dict[str, Any] = {
                    "hotelId": context.hotel_id,
                    "hotel_id": context.hotel_id,
                    "hotelGuid": context.hotel_guid,
                    "hotel_guid": context.hotel_guid,
                    "sessionId": context.session_id,
                    "session_id": context.session_id,
                    "hotelCode": context.hotel_code,
                    **dict(path_params or {}),
                }
                if override.method:
                    final_method = override.method.upper()
                if override.path:
                    final_path = override.path
                if override.query_template:
                    rendered_query = render_template(override.query_template, variables)
                    for k, v in rendered_query.items():
                        final_params.setdefault(k, v)
                if override.body_template is not None:
                    rendered_body = render_template(override.body_template, variables)
                    if isinstance(final_body, Mapping):
                        merged = dict(rendered_body)
                        merged.update(final_body)
                        final_body = merged
                    elif final_body is None:
                        final_body = dict(rendered_body)

        request = GatewayRequest(
            method=final_method,
            url=self.url(final_path),
            path_params=dict(path_params or {}),
            params=final_params,
            headers=dict(headers or {}),
            json=final_body,
            inject_query=inject_query,
            inject_body=inject_body,
            scope=scope,
            retry_safe=retry_safe,
        )
        try:
            response = await self.auth.send_authenticated(request)
        except GatewayError as exc:
            raise HelperError(f"gateway error in {helper.name}: {exc}", code="GATEWAY_ERROR") from exc

        if response.status_code >= 400:
            raise HelperError(
                f"PMS returned HTTP {response.status_code} for {helper.name}",
                code="PMS_HTTP_ERROR",
                status_code=response.status_code,
            )
        return response

    async def prefetch_static(self, caller_id: str) -> dict[str, Any]:
        """Prefetch hotel profile, room types/images, and meal plans/countries in parallel (D-32, D-44)."""
        from backend.helpers.read_helpers import (
            get_hotel_profile,
            get_meal_plans_and_countries,
            get_room_types_and_images,
        )

        profile_res, rt_res, mp_res = await asyncio.gather(
            get_hotel_profile(self, caller_id),
            get_room_types_and_images(self, caller_id),
            get_meal_plans_and_countries(self, caller_id),
        )
        return {
            "profile": profile_res.data,
            "room_types": rt_res.data,
            "meal_plans": mp_res.data.get("meal_plans", ()),
            "countries": mp_res.data.get("countries", ()),
        }
