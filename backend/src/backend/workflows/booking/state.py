"""Booking and payment state machine (BL-15, D-42, D-60, D-70, D-82, D-93)."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


class InvalidStateTransitionError(ValueError):
    """Raised when a transition violates BL-15 or is attempted by a non-Supervisor."""


class BookingState(StrEnum):
    SELECTING = "Selecting"
    SUMMARY = "Summary"
    AWAITING_CONFIRM = "Awaiting confirm"
    RE_CHECKING = "Re-checking"
    RESERVING = "Reserving"
    PAYMENT_NOT_STARTED = "Payment not started"
    PAYMENT_PENDING = "Payment pending"
    PAID_VERIFIED = "Paid verified"
    UNPAID_HOTEL_ALERTED = "Unpaid: hotel alerted"
    STATUS_UNREADABLE = "Status unreadable"
    NEEDS_HOTEL = "Needs hotel"
    COMPLETE = "Complete"
    END = "End"


ALLOWED_TRANSITIONS: dict[BookingState, frozenset[BookingState]] = {
    BookingState.SELECTING: frozenset({BookingState.SUMMARY}),
    BookingState.SUMMARY: frozenset({BookingState.AWAITING_CONFIRM}),
    BookingState.AWAITING_CONFIRM: frozenset({BookingState.RE_CHECKING, BookingState.SUMMARY}),
    BookingState.RE_CHECKING: frozenset({BookingState.RESERVING, BookingState.SUMMARY}),
    BookingState.RESERVING: frozenset(
        {
            BookingState.PAYMENT_PENDING,
            BookingState.SUMMARY,
            BookingState.PAYMENT_NOT_STARTED,
        }
    ),
    BookingState.PAYMENT_NOT_STARTED: frozenset({BookingState.RESERVING, BookingState.END}),
    BookingState.PAYMENT_PENDING: frozenset(
        {
            BookingState.PAID_VERIFIED,
            BookingState.UNPAID_HOTEL_ALERTED,
            BookingState.STATUS_UNREADABLE,
            BookingState.NEEDS_HOTEL,
        }
    ),
    BookingState.PAID_VERIFIED: frozenset({BookingState.COMPLETE, BookingState.NEEDS_HOTEL}),
    BookingState.UNPAID_HOTEL_ALERTED: frozenset(
        {BookingState.PAYMENT_PENDING, BookingState.END}
    ),
    BookingState.STATUS_UNREADABLE: frozenset({BookingState.COMPLETE, BookingState.END}),
    BookingState.NEEDS_HOTEL: frozenset({BookingState.END}),
    BookingState.COMPLETE: frozenset({BookingState.END}),
    BookingState.END: frozenset(),
}


@dataclass(frozen=True, slots=True)
class StateTransitionRecord:
    from_state: BookingState
    to_state: BookingState
    actor: str
    reason: str
    at: datetime
    idempotent: bool = False


@dataclass(frozen=True, slots=True)
class StateTransitionResult:
    state: BookingState
    changed: bool
    idempotent: bool
    record: StateTransitionRecord


@dataclass(slots=True)
class BookingStateMachine:
    """Supervisor-only idempotent state machine for BL-15."""

    current_state: BookingState = BookingState.SELECTING
    history: list[StateTransitionRecord] = field(default_factory=list)

    def transition(
        self,
        target: BookingState,
        *,
        actor: str = "supervisor",
        reason: str = "",
        now: datetime | None = None,
    ) -> StateTransitionResult:
        if actor != "supervisor":
            raise InvalidStateTransitionError(
                f"Only supervisor may change booking state, got '{actor}'."
            )

        ts = now or datetime.now(tz=UTC)
        if target is self.current_state:
            rec = StateTransitionRecord(
                from_state=self.current_state,
                to_state=target,
                actor=actor,
                reason=reason or "idempotent re-entry",
                at=ts,
                idempotent=True,
            )
            self.history.append(rec)
            return StateTransitionResult(
                state=self.current_state,
                changed=False,
                idempotent=True,
                record=rec,
            )

        allowed = ALLOWED_TRANSITIONS.get(self.current_state, frozenset())
        if target not in allowed:
            raise InvalidStateTransitionError(
                f"Cannot transition from {self.current_state.value} to {target.value}."
            )

        rec = StateTransitionRecord(
            from_state=self.current_state,
            to_state=target,
            actor=actor,
            reason=reason,
            at=ts,
            idempotent=False,
        )
        self.current_state = target
        self.history.append(rec)
        return StateTransitionResult(
            state=self.current_state,
            changed=True,
            idempotent=False,
            record=rec,
        )
