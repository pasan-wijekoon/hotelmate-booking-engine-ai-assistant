from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from uuid import uuid4


@dataclass(frozen=True, slots=True)
class SessionContext:
    hotel_id: int
    session_id: str
    trace_id: str
    # PMS identifiers of the same hotel, used by the outbound gateway.
    hotel_guid: str | None = None
    hotel_code: str | None = None


@dataclass(frozen=True, slots=True)
class PlatformContext:
    scope: str
    trace_id: str


_session_context: ContextVar[SessionContext | None] = ContextVar(
    "session_context", default=None
)
_platform_context: ContextVar[PlatformContext | None] = ContextVar(
    "platform_context", default=None
)


def new_trace_id() -> str:
    return uuid4().hex


def normalize_hotel_id(value: object) -> int:
    if isinstance(value, bool):
        raise TypeError("hotel_id must be a 64-bit integer")
    if isinstance(value, int):
        normalized = value
    elif isinstance(value, str) and value.strip():
        try:
            normalized = int(value.strip(), 10)
        except ValueError as exc:
            raise ValueError("hotel_id must be a base-10 integer") from exc
    else:
        raise ValueError("hotel_id must be a 64-bit integer")
    if not -(2**63) <= normalized < 2**63:
        raise ValueError("hotel_id is outside the int64 range")
    return normalized


def get_session_context() -> SessionContext:
    context = _session_context.get()
    if context is None:
        raise RuntimeError("a session context is required")
    return context


def get_optional_session_context() -> SessionContext | None:
    return _session_context.get()


def get_optional_platform_context() -> PlatformContext | None:
    return _platform_context.get()


@contextmanager
def session_context(
    hotel_id: int,
    session_id: str,
    trace_id: str | None = None,
    *,
    hotel_guid: str | None = None,
    hotel_code: str | None = None,
) -> Iterator[SessionContext]:
    context = SessionContext(
        normalize_hotel_id(hotel_id),
        session_id,
        trace_id or new_trace_id(),
        hotel_guid,
        hotel_code,
    )
    token: Token[SessionContext | None] = _session_context.set(context)
    try:
        yield context
    finally:
        _session_context.reset(token)


@contextmanager
def platform_context(
    scope: str, trace_id: str | None = None
) -> Iterator[PlatformContext]:
    context = PlatformContext(scope, trace_id or new_trace_id())
    token: Token[PlatformContext | None] = _platform_context.set(context)
    try:
        yield context
    finally:
        _platform_context.reset(token)
