"""Outbound gateway: allow-list, SSRF, mode registry, limits, retries and traces."""

import asyncio
import json as jsonlib
import logging
import time
import zlib
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from opentelemetry import trace

from backend.core.context import (
    SessionContext,
    get_optional_platform_context,
    get_optional_session_context,
)
from backend.gateway.client import create_http_client
from backend.gateway.errors import GatewayRefused, GatewayUnavailable, RefusalReason
from backend.gateway.identity import assert_identifiers, build_url, context_value
from backend.gateway.limits import TokenBuckets
from backend.gateway.mode_registry import (
    check_ai_call,
    check_write,
    current_component,
    mark_write_sent,
)
from backend.gateway.policy import (
    EgressPolicy,
    Origin,
    Resolver,
    parse_origin,
    system_resolver,
)

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)

LeaseGuard = Callable[[SessionContext], Awaitable[bool]]

_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"}
_SAFE_METHODS = {"GET", "HEAD"}
_RETRY_STATUSES = {429, 502, 503, 504}
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_FORBIDDEN_HEADERS = {
    "accept-encoding",
    "connection",
    "content-length",
    "host",
    "proxy-authorization",
    "transfer-encoding",
    "x-trace-id",
}


class Scope(StrEnum):
    SESSION = "session"
    PLATFORM = "platform"


@dataclass(frozen=True, slots=True)
class GatewayLimits:
    total_timeout: float = 8.0
    # Per attempt, for retry-safe calls, so a hung attempt leaves time to retry.
    attempt_timeout: float = 5.0
    connect_timeout: float = 3.0
    max_retries: int = 2
    backoff: float = 0.2
    max_redirects: int = 3
    max_request_bytes: int = 256 * 1024
    max_response_bytes: int = 2 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class GatewayRequest:
    method: str
    url: str  # may hold path placeholders such as {hotelId} or {reservationId}
    path_params: Mapping[str, object] = field(default_factory=dict)
    params: Mapping[str, object] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    json: Any = None
    # Identifiers the gateway adds from the session context, e.g. ("hotelId",).
    inject_query: tuple[str, ...] = ()
    inject_body: tuple[str, ...] = ()
    scope: Scope = Scope.SESSION
    # None: only GET/HEAD are retried. True marks a read-only POST as retryable.
    retry_safe: bool | None = None


@dataclass(frozen=True, slots=True)
class GatewayResponse:
    status_code: int
    headers: httpx.Headers
    content: bytes
    fetched_at: datetime
    trace_id: str
    attempts: int

    def json(self) -> Any:
        return jsonlib.loads(self.content)


def _component_label() -> tuple[str, str]:
    caller = current_component()
    return (caller.caller_id, caller.mode.value) if caller else ("-", "-")


def _decode(raw: bytes, encoding: str, limit: int) -> bytes:
    """Decompress with a hard output cap (decompression-bomb safe)."""
    encoding = encoding.strip().lower()
    if encoding in ("", "identity"):
        return raw
    if encoding not in ("gzip", "deflate"):
        raise GatewayRefused(RefusalReason.BAD_REQUEST, "unsupported content encoding")
    decompressor = zlib.decompressobj(zlib.MAX_WBITS | 32)
    try:
        data = decompressor.decompress(raw, limit + 1)
    except zlib.error as exc:
        raise GatewayUnavailable(
            "corrupt compressed response", maybe_sent=True
        ) from exc
    if len(data) > limit:
        raise GatewayRefused(RefusalReason.SIZE_LIMIT, "response too large")
    if not decompressor.eof:
        raise GatewayUnavailable("truncated compressed response", maybe_sent=True)
    return data


class OutboundGateway:
    def __init__(
        self,
        policy: EgressPolicy,
        *,
        limits: GatewayLimits | None = None,
        rate_limiter: TokenBuckets | None = None,
        resolver: Resolver = system_resolver,
        transport: httpx.AsyncBaseTransport | None = None,
        proxy: str | None = None,
        lease_guard: LeaseGuard | None = None,
        ai_origins: Iterable[str] = (),
    ):
        self.policy = policy
        self.limits = limits or GatewayLimits()
        self.rate_limiter = rate_limiter or TokenBuckets(20, 10.0)
        self.resolver = resolver
        self.lease_guard = lease_guard
        # Calls to these origins are AI-service calls (mode registry, P-41).
        self.ai_origins = frozenset(parse_origin(url) for url in ai_origins)
        self._transport = transport
        self._proxy = proxy or None
        # One client per host: connections pinned to an IP are never shared
        # between host names that happen to resolve to the same address.
        self._clients: dict[str, httpx.AsyncClient] = {}

    async def aclose(self) -> None:
        clients, self._clients = list(self._clients.values()), {}
        for client in clients:
            await client.aclose()

    def _client(self, host: str) -> httpx.AsyncClient:
        if host not in self._clients:
            self._clients[host] = create_http_client(
                transport=self._transport, proxy=self._proxy
            )
        return self._clients[host]

    def _contexts(self, scope: Scope) -> tuple[SessionContext | None, str, str]:
        """Return (session context, rate-limit tenant, trace id)."""
        session = get_optional_session_context()
        if scope is Scope.SESSION:
            if session is None:
                raise GatewayRefused(RefusalReason.CONTEXT, "no session context")
            return session, f"hotel:{session.hotel_id}", session.trace_id
        platform = get_optional_platform_context()
        if platform is None or session is not None:
            # A guest turn must never escape tenant checks via platform scope.
            raise GatewayRefused(
                RefusalReason.CONTEXT,
                "platform calls need a platform context and no session context",
            )
        return None, f"platform:{platform.scope}", platform.trace_id

    def _prepare(
        self, request: GatewayRequest, context: SessionContext | None
    ) -> tuple[str, str, dict[str, str], bytes | None]:
        method = request.method.upper()
        if method not in _METHODS:
            raise GatewayRefused(RefusalReason.BAD_REQUEST, "method is not allowed")
        headers = {key.lower(): value for key, value in request.headers.items()}
        if _FORBIDDEN_HEADERS & headers.keys():
            raise GatewayRefused(RefusalReason.BAD_REQUEST, "reserved header")

        params = dict(request.params)
        for name in request.inject_query:
            expected = context_value(name, context)
            if name in params:
                assert_identifiers({name: params[name]}, context)  # type: ignore[arg-type]
            params[name] = expected
        payload = request.json
        if request.inject_body:
            if payload is not None and not isinstance(payload, Mapping):
                raise GatewayRefused(
                    RefusalReason.BAD_REQUEST, "body must be an object to inject"
                )
            payload = dict(payload or {})
            for name in request.inject_body:
                expected = context_value(name, context)
                if name in payload:
                    assert_identifiers({name: payload[name]}, context)  # type: ignore[arg-type]
                attribute_is_int = name.lower().replace("_", "") == "hotelid"
                payload[name] = int(expected) if attribute_is_int else expected
        if context is not None:
            assert_identifiers(payload, context)

        url = build_url(request.url, request.path_params, params, context)
        body = None
        if payload is not None:
            body = jsonlib.dumps(payload, separators=(",", ":")).encode()
            if len(body) > self.limits.max_request_bytes:
                raise GatewayRefused(RefusalReason.SIZE_LIMIT, "request too large")
            headers["content-type"] = "application/json"
        headers["accept-encoding"] = "gzip, deflate"
        return method, url, headers, body

    async def send(self, request: GatewayRequest) -> GatewayResponse:
        """Make one logical call. HTTP error statuses are returned, not raised."""
        try:
            return await self._send(request)
        except GatewayRefused as exc:
            session = get_optional_session_context()
            platform = get_optional_platform_context()
            active = session or platform
            logger.warning(
                "outbound refused trace_id=%s caller=%s mode=%s reason=%s detail=%s",
                active.trace_id if active else "-",
                *_component_label(),
                exc.reason.value,
                exc.detail,
            )
            raise

    async def _send(self, request: GatewayRequest) -> GatewayResponse:
        context, tenant, trace_id = self._contexts(request.scope)
        # Every guest-turn call must be attributable to a component.
        if context is not None and current_component() is None:
            raise GatewayRefused(RefusalReason.MODE, "no registered component")
        method, url, headers, body = self._prepare(request, context)
        headers["x-trace-id"] = trace_id
        retryable = (
            method in _SAFE_METHODS
            if request.retry_safe is None
            else request.retry_safe
        )
        origin = self.policy.check_url(url)
        # A read-only POST is marked retry_safe. An AI request is not a write.
        is_write = (
            method not in _SAFE_METHODS
            and not (method == "POST" and request.retry_safe is True)
            and origin not in self.ai_origins
        )
        if is_write:
            check_write(context)
        started = time.monotonic()
        state = {"attempts": 0, "sent": False, "status": 0, "write": is_write}
        outcome = "error"
        with tracer.start_as_current_span("gateway.send") as span:
            span.set_attribute("server.address", origin.host)
            span.set_attribute("http.request.method", method)
            span.set_attribute("app.trace_id", trace_id)
            try:
                async with asyncio.timeout(self.limits.total_timeout):
                    response = await self._attempts(
                        context, tenant, method, url, headers, body, retryable, state
                    )
                outcome = "ok"
            except TimeoutError as exc:
                outcome = "timeout"
                raise GatewayUnavailable(
                    "gateway time limit reached", maybe_sent=bool(state["sent"])
                ) from exc
            except GatewayRefused as exc:
                outcome = exc.reason.value
                raise
            finally:
                # Host and template only: the query may hold guest data.
                logger.info(
                    "outbound trace_id=%s tenant=%s caller=%s mode=%s method=%s "
                    "host=%s path=%s outcome=%s status=%s attempts=%s ms=%d",
                    trace_id,
                    tenant,
                    *_component_label(),
                    method,
                    origin.host,
                    urlsplit(request.url).path,
                    outcome,
                    state["status"],
                    state["attempts"],
                    (time.monotonic() - started) * 1000,
                )
        status, response_headers, content = response
        return GatewayResponse(
            status,
            response_headers,
            content,
            datetime.now(tz=UTC),
            trace_id,
            int(state["attempts"]),
        )

    async def _attempts(
        self,
        context: SessionContext | None,
        tenant: str,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        retryable: bool,
        state: dict[str, Any],
    ) -> tuple[int, httpx.Headers, bytes]:
        max_attempts = 1 + (min(self.limits.max_retries, 2) if retryable else 0)
        attempt_timeout = (
            self.limits.attempt_timeout if retryable else self.limits.total_timeout
        )
        deadline = time.monotonic() + self.limits.total_timeout
        for attempt in range(1, max_attempts + 1):
            state["attempts"] = attempt
            delay = self.limits.backoff * 2 ** (attempt - 1)
            try:
                async with asyncio.timeout(attempt_timeout):
                    result = await self._follow(
                        context, tenant, method, url, headers, body, state
                    )
            except (httpx.TransportError, TimeoutError) as exc:
                if attempt == max_attempts:
                    raise GatewayUnavailable(
                        f"transport failure ({type(exc).__name__})",
                        # A failed connect means nothing left the process.
                        maybe_sent=bool(state["sent"])
                        and not isinstance(
                            exc, (httpx.ConnectError, httpx.ConnectTimeout)
                        ),
                    ) from exc
            else:
                status, response_headers, _ = result
                if status not in _RETRY_STATUSES or attempt == max_attempts:
                    return result
                retry_after = response_headers.get("retry-after", "")
                if retry_after.isdigit():
                    delay = float(retry_after)
                if status == 429 and not retry_after.isdigit():
                    return result
                if delay >= deadline - time.monotonic():
                    return result
            await asyncio.sleep(delay)
        raise AssertionError("unreachable")

    async def _follow(
        self,
        context: SessionContext | None,
        tenant: str,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        state: dict[str, Any],
    ) -> tuple[int, httpx.Headers, bytes]:
        for _ in range(self.limits.max_redirects + 1):
            origin = self.policy.check_url(url)
            if origin in self.ai_origins:
                check_ai_call()  # every hop, so a redirect cannot get around it
            addresses = await self.policy.resolve(origin, self.resolver)
            if (
                context is not None
                and self.lease_guard is not None
                and not await self.lease_guard(context)
            ):
                raise GatewayRefused(RefusalReason.LEASE, "worker lease lost")
            if not self.rate_limiter.allow((tenant, origin.host)):
                raise GatewayRefused(RefusalReason.RATE_LIMIT, "outbound rate limit")
            status, response_headers, content = await self._connect(
                origin, addresses, method, url, headers, body, state
            )
            state["status"] = status
            location = response_headers.get("location")
            if status not in _REDIRECT_STATUSES or not location:
                return status, response_headers, content
            if method not in _SAFE_METHODS:
                raise GatewayRefused(
                    RefusalReason.REDIRECT, "writes do not follow redirects"
                )
            url = urljoin(url, location)
            target = self.policy.check_url(url)
            if context is not None:
                # Re-check tenant identifiers in the redirect target.
                url = build_url(url, {}, {}, context)
            if target != origin:
                headers = {
                    key: value
                    for key, value in headers.items()
                    if key in ("accept", "accept-encoding", "x-trace-id")
                }
        raise GatewayRefused(RefusalReason.REDIRECT, "too many redirects")

    async def _connect(
        self,
        origin: Origin,
        addresses: list[str],
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        state: dict[str, Any],
    ) -> tuple[int, httpx.Headers, bytes]:
        """Try each validated address. Only connect failures move to the next,
        because nothing has been sent yet (safe for writes too)."""
        if self._proxy is not None:
            addresses = addresses[:1]
        for address in addresses[:-1]:
            try:
                return await self._exchange(
                    origin, address, method, url, headers, body, state
                )
            except (httpx.ConnectError, httpx.ConnectTimeout):
                continue
        return await self._exchange(
            origin, addresses[-1], method, url, headers, body, state
        )

    async def _exchange(
        self,
        origin: Origin,
        address: str,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        state: dict[str, Any],
    ) -> tuple[int, httpx.Headers, bytes]:
        headers = dict(headers)
        extensions: dict[str, Any] = {}
        if self._proxy is None:
            # Connect to the address that was just validated (no second lookup,
            # so DNS rebinding cannot swap it). TLS still verifies the host name.
            parts = urlsplit(url)
            netloc = f"[{address}]" if ":" in address else address
            headers["host"] = parts.netloc
            extensions["sni_hostname"] = origin.host
            url = urlunsplit(parts._replace(netloc=f"{netloc}:{origin.port}"))
        # With a proxy the proxy resolves the name and must enforce its own
        # allow-list; httpcore cannot verify TLS for an IP through a tunnel.
        client = self._client(origin.host)
        outgoing = client.build_request(
            method,
            url,
            headers=headers,
            content=body,
            extensions=extensions,
            timeout=httpx.Timeout(
                self.limits.total_timeout, connect=self.limits.connect_timeout
            ),
        )
        state["sent"] = True
        try:
            response = await client.send(outgoing, stream=True)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise  # nothing left the process
        except BaseException:
            if state["write"]:
                mark_write_sent()
            raise
        if state["write"]:
            mark_write_sent()
        try:
            limit = self.limits.max_response_bytes
            declared = response.headers.get("content-length", "")
            if method != "HEAD" and declared.isdigit() and int(declared) > limit:
                raise GatewayRefused(RefusalReason.SIZE_LIMIT, "response too large")
            raw = bytearray()
            if response.is_stream_consumed:
                # In-memory responses (test transports) are already decoded.
                raw.extend(response.content)
                encoding = ""
            else:
                async for chunk in response.aiter_raw():
                    raw.extend(chunk)
                    if len(raw) > limit:
                        break
                encoding = response.headers.get("content-encoding", "")
            if len(raw) > limit:
                raise GatewayRefused(RefusalReason.SIZE_LIMIT, "response too large")
            content = _decode(bytes(raw), encoding, limit) if raw else b""
            return response.status_code, response.headers, content
        finally:
            await response.aclose()


def build_gateway(settings: Any, **overrides: Any) -> OutboundGateway:
    """Create the process-wide gateway from application settings."""
    ai_origins = list(getattr(settings, "ai_service_origins", ()))
    allowed = [*settings.egress_allowed_origins, *ai_origins]
    if settings.pms_login_url:
        allowed.append(settings.pms_login_url)
    private: list[str] = []
    private = list(settings.egress_private_origins)
    options: dict[str, Any] = {
        "ai_origins": ai_origins,
        "proxy": settings.egress_proxy_url or None,
        "rate_limiter": TokenBuckets(
            settings.egress_rate_capacity, settings.egress_rate_per_second
        ),
    }
    options.update(overrides)
    return OutboundGateway(EgressPolicy(allowed, private), **options)
