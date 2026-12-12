"""Mode registry (DFD 3.9, 6.3, P-41).

Every component has a caller ID and one control mode. The running component is
held in a context variable, so the gateway knows who is calling without trusting
an argument supplied with the call.

- R and H components cannot call the AI service.
- M and H components cannot write.
- G components write only with a recorded approval.

Writes are judged against the whole call chain (the strictest mode wins), so a
component cannot gain write rights by nesting another one. AI access is judged
on the innermost component only, so a rule workflow may hand the wording of a
prompt to an M component.
"""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from backend.core.context import SessionContext
from backend.gateway.errors import GatewayRefused, RefusalReason
from backend.gateway.registry import (
    CUSTOM_ASSISTANT_PREFIX,
    CUSTOM_HELPER_PREFIX,
    DEFAULT_CALLERS,
    Caller,
    Mode,
)

AI_MODES = frozenset({Mode.LANGUAGE, Mode.GOVERNED})
NO_WRITE_MODES = frozenset({Mode.LANGUAGE, Mode.HUMAN})
_FIXED_MODES = {
    CUSTOM_ASSISTANT_PREFIX: Mode.GOVERNED,
    CUSTOM_HELPER_PREFIX: Mode.RULES,
}

_chain: ContextVar[tuple[Caller, ...]] = ContextVar("component_chain", default=())


@dataclass(slots=True)
class WriteGrant:
    """One authorised write, issued by `ActionGate.run`."""

    caller_id: str
    hotel_id: int
    session_id: str
    approved: bool  # the gate verified a recorded approval
    used: bool = False  # a G component may spend an approval once
    sent: bool = False  # a write may have left the process
    closed: bool = False


_grant: ContextVar[WriteGrant | None] = ContextVar("write_grant", default=None)


def component_chain() -> tuple[Caller, ...]:
    """Running components, outermost first."""
    return _chain.get()


def current_component() -> Caller | None:
    chain = _chain.get()
    return chain[-1] if chain else None


@contextmanager
def write_grant(grant: WriteGrant) -> Iterator[WriteGrant]:
    token = _grant.set(grant)
    try:
        yield grant
    finally:
        # Tasks started inside keep a copy of the context, so close it too.
        grant.closed = True
        _grant.reset(token)


def check_ai_call() -> Caller:
    """Call before every AI-service request (gateway and chat middleware)."""
    caller = current_component()
    if caller is None:
        raise GatewayRefused(RefusalReason.MODE, "AI call from no component")
    if caller.mode not in AI_MODES:
        raise GatewayRefused(
            RefusalReason.MODE,
            f"{caller.caller_id} ({caller.mode}) cannot call the AI service",
        )
    return caller


def check_write(context: SessionContext | None) -> None:
    """Refuse a write the running chain may not make; spend a G approval."""
    chain = _chain.get()
    for caller in chain:
        if caller.mode in NO_WRITE_MODES:
            raise GatewayRefused(
                RefusalReason.MODE,
                f"{caller.caller_id} ({caller.mode}) cannot write",
            )
    if not any(caller.mode is Mode.GOVERNED for caller in chain):
        return
    grant = _grant.get()
    if (
        grant is None
        or context is None
        or not grant.approved
        or grant.used
        or grant.closed
        or grant.hotel_id != context.hotel_id
        or grant.session_id != context.session_id
        or grant.caller_id not in {caller.caller_id for caller in chain}
    ):
        raise GatewayRefused(
            RefusalReason.MODE, "governed write without a recorded approval"
        )
    grant.used = True


def mark_write_sent() -> None:
    grant = _grant.get()
    if grant is not None:
        grant.sent = True


class ModeRegistry:
    """Who exists and in which mode. A mode never changes at run time (HL-12)."""

    def __init__(self, callers: Iterable[Caller] = DEFAULT_CALLERS):
        self._callers: dict[str, Caller] = {}
        for caller in callers:
            self.register(caller)

    def register(self, caller: Caller) -> None:
        if not caller.caller_id or not isinstance(caller.mode, Mode):
            raise ValueError("a component needs a caller ID and a mode")
        if caller.caller_id in self._callers:
            raise ValueError(f"caller {caller.caller_id} is already registered")
        for prefix, mode in _FIXED_MODES.items():
            if caller.caller_id.startswith(prefix) and caller.mode is not mode:
                raise ValueError(f"{prefix} components must be mode {mode}")
        self._callers[caller.caller_id] = caller

    def get(self, caller_id: str) -> Caller | None:
        return self._callers.get(caller_id)

    def callers(self) -> tuple[Caller, ...]:
        return tuple(self._callers.values())

    @contextmanager
    def running(self, caller_id: str) -> Iterator[Caller]:
        """Run a block as a registered component."""
        caller = self.get(caller_id)
        if caller is None:
            raise GatewayRefused(RefusalReason.NOT_ALLOWED, "unknown component")
        token = _chain.set((*_chain.get(), caller))
        try:
            yield caller
        finally:
            _chain.reset(token)
