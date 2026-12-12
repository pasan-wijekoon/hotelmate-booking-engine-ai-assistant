"""Action gate (DFD 6.3): code, not AI, decides whether each helper call may run."""

import logging
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, TypeVar

from backend.core.context import SessionContext, get_optional_session_context
from backend.gateway.errors import (
    GatewayRefused,
    GatewayUnavailable,
    RefusalReason,
)
from backend.gateway.facts import (
    ApprovalSource,
    EmailType,
    GateStore,
    OrderFacts,
    ReservationStatus,
    Summary,
)
from backend.gateway.mode_registry import (
    NO_WRITE_MODES,
    ModeRegistry,
    WriteGrant,
    component_chain,
    write_grant,
)
from backend.gateway.registry import (
    WRITE_HELPERS,
    Caller,
    Helper,
    Mode,
)
from backend.gateway.search_budget import SearchBudget, SearchLimits, StopReason

logger = logging.getLogger(__name__)
T = TypeVar("T")

MAX_PAYMENT_SESSIONS = 3
_GUEST_SOURCES = {ApprovalSource.WIDGET_BUTTON, ApprovalSource.TYPED_YES}
# Gateway refusals that happen before a write leaves the process.
_NOT_SENT = {
    RefusalReason.CONTEXT,
    RefusalReason.IDENTITY_MISMATCH,
    RefusalReason.NOT_ALLOWED,
    RefusalReason.BLOCKED_ADDRESS,
    RefusalReason.RATE_LIMIT,
    RefusalReason.LEASE,
    RefusalReason.MODE,
}
_MAX_TRACKED_MESSAGES = 1_000


class GateReason(StrEnum):
    NO_APPROVAL = "NO_APPROVAL"
    BUDGET = "BUDGET"
    MODE = "MODE"
    NOT_ALLOWED = "NOT_ALLOWED"  # caller, allow-list or context
    STATE = "STATE"  # a precondition of the write does not hold
    DUPLICATE = "DUPLICATE"  # the write was already claimed
    DISABLED = "DISABLED"  # write switched off by a release gate


class GateRefused(Exception):
    def __init__(
        self,
        reason: GateReason,
        detail: str,
        stop_reason: StopReason | None = None,
    ):
        super().__init__(f"{reason.value}: {detail}")
        self.reason = reason
        self.detail = detail
        self.stop_reason = stop_reason


@dataclass(frozen=True, slots=True)
class Refusal:
    """Handed to the recorder (Supervisor / run record)."""

    hotel_id: int | None
    session_id: str | None
    trace_id: str | None
    caller_id: str
    helper: Helper
    reason: GateReason
    detail: str


@dataclass(frozen=True, slots=True)
class WriteTarget:
    """What to act on. Deliberately has no amount, recipient or approval."""

    order_reference: str | None = None
    package_id: str | None = None
    email_type: EmailType | None = None
    alert_trigger: str | None = None


@dataclass(frozen=True, slots=True)
class Permit:
    helper: Helper
    hotel_id: int
    session_id: str
    arguments: dict[str, Any]  # filled by code; use these, not the caller's
    claim_key: str | None = None
    caller_id: str = ""
    approved: bool = False  # a recorded approval was verified


class ActionGate:
    def __init__(
        self,
        store: GateStore,
        *,
        registry: ModeRegistry | None = None,
        limits: SearchLimits | None = None,
        # Stays off until payment proof (O-54) and the PATCH test (O-56) exist.
        paid_write_enabled: bool = False,
        recorder: Callable[[Refusal], Awaitable[None]] | None = None,
    ):
        self.store = store
        self.registry = registry or ModeRegistry()
        self.limits = limits or SearchLimits()
        self.paid_write_enabled = paid_write_enabled
        self.recorder = recorder
        self._budgets: OrderedDict[tuple[int, str, str], SearchBudget] = OrderedDict()

    def register(self, caller: Caller) -> None:
        self.registry.register(caller)

    # -- entry points -----------------------------------------------------

    async def authorize(
        self, caller_id: str, helper: Helper, target: WriteTarget | None = None
    ) -> Permit:
        """Allow or refuse one helper call. Helper 17 uses `authorize_search`."""
        try:
            context, caller = self._check_caller(caller_id, helper)
            if helper is Helper.CHECK_STAY_CANDIDATE:
                raise GateRefused(GateReason.BUDGET, "use authorize_search")
            if helper not in WRITE_HELPERS:
                return Permit(
                    helper,
                    context.hotel_id,
                    context.session_id,
                    {},
                    caller_id=caller_id,
                )
            # The whole chain counts: nesting cannot add write rights.
            modes = {c.mode for c in component_chain() or (caller,)}
            if blocked := sorted(modes & NO_WRITE_MODES):
                raise GateRefused(GateReason.MODE, f"{blocked[0]} cannot write")
            permit = await self._write(
                context, Mode.GOVERNED in modes, helper, target or WriteTarget()
            )
            return replace(permit, caller_id=caller_id)
        except GateRefused as exc:
            await self._record(caller_id, helper, exc)
            raise

    async def authorize_search(
        self,
        caller_id: str,
        message_id: str,
        candidates: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        """Charge a helper 17 batch; returns the new candidates keyed by id."""
        helper = Helper.CHECK_STAY_CANDIDATE
        try:
            context, _ = self._check_caller(caller_id, helper)
            budget = self.budget(message_id)
            fresh = budget.fresh(candidates)
            problem = budget.problem(len(candidates), len(fresh))
            if problem is None and not await self.store.reserve_candidates(
                context.hotel_id,
                context.session_id,
                len(fresh),
                self.limits.candidates_per_session,
            ):
                problem = StopReason.BUDGET_CANDIDATES
            if problem is not None:
                budget.stop_reason = problem
                raise GateRefused(GateReason.BUDGET, problem.value, problem)
            budget.charge(list(fresh))
            return fresh
        except GateRefused as exc:
            await self._record(caller_id, helper, exc)
            raise

    def budget(self, message_id: str) -> SearchBudget:
        """One budget per guest message; a replan gets the same one back."""
        context = self._context()
        key = (context.hotel_id, context.session_id, message_id)
        if key not in self._budgets:
            self._budgets[key] = SearchBudget(self.limits)
            while len(self._budgets) > _MAX_TRACKED_MESSAGES:
                self._budgets.popitem(last=False)
        return self._budgets[key]

    async def run(
        self,
        caller_id: str,
        helper: Helper,
        call: Callable[[Permit], Awaitable[T]],
        target: WriteTarget | None = None,
    ) -> T:
        """Authorize, then call as that component.

        A write gets a grant the gateway checks. The claim is freed only if
        nothing was sent.
        """
        permit = await self.authorize(caller_id, helper, target)
        grant = None
        if helper in WRITE_HELPERS:
            grant = WriteGrant(
                caller_id, permit.hotel_id, permit.session_id, permit.approved
            )
        try:
            with self.registry.running(caller_id):
                if grant is None:
                    return await call(permit)
                with write_grant(grant):
                    return await call(permit)
        except GatewayRefused as exc:
            if exc.reason in _NOT_SENT and not (grant and grant.sent):
                await self.release(permit)
            raise
        except GatewayUnavailable as exc:
            if not exc.maybe_sent and not (grant and grant.sent):
                await self.release(permit)
            raise

    async def release(self, permit: Permit) -> None:
        """Only after code has confirmed the write did not take effect (D-52)."""
        if permit.claim_key is not None:
            await self.store.release(permit.hotel_id, permit.claim_key)

    # -- checks -----------------------------------------------------------

    def _context(self) -> SessionContext:
        context = get_optional_session_context()
        if context is None:
            raise GateRefused(GateReason.NOT_ALLOWED, "no session context")
        return context

    def _check_caller(
        self, caller_id: str, helper: Helper
    ) -> tuple[SessionContext, Caller]:
        context = self._context()
        caller = self.registry.get(caller_id)
        if caller is None:
            raise GateRefused(GateReason.NOT_ALLOWED, "unknown caller")
        chain = component_chain()
        if chain and chain[-1].caller_id != caller_id:
            raise GateRefused(
                GateReason.NOT_ALLOWED, "caller is not the running component"
            )
        if helper not in caller.helpers:
            raise GateRefused(GateReason.NOT_ALLOWED, "helper not on allow-list")
        return context, caller

    async def _order(
        self, context: SessionContext, reference: str | None
    ) -> OrderFacts:
        facts = None
        if reference:
            facts = await self.store.order(
                context.hotel_id, context.session_id, reference
            )
        if facts is None or facts.order_reference != reference:
            raise GateRefused(GateReason.STATE, "unknown order")
        return facts

    def _approved(self, context: SessionContext, facts: OrderFacts) -> Summary:
        """The guest confirmed this exact version of this summary."""
        summary, approval = facts.summary, facts.approval
        if (
            summary is None
            or approval is None
            or approval.source not in _GUEST_SOURCES
            or approval.object_id != summary.summary_id
            or approval.version != summary.version
            or approval.hotel_id != context.hotel_id
            or approval.session_id != context.session_id
        ):
            raise GateRefused(GateReason.NO_APPROVAL, "summary is not confirmed")
        return summary

    async def _write(
        self,
        context: SessionContext,
        governed: bool,
        helper: Helper,
        target: WriteTarget,
    ) -> Permit:
        approved = False
        if helper is Helper.SEND_EMAIL:
            key, arguments = await self._email(context, governed, target)
            approved = governed  # _email refuses a G write without approval
        else:
            facts = await self._order(context, target.order_reference)
            summary = self._approved(context, facts)
            approved = True
            if helper is Helper.CREATE_RESERVATION:
                key, arguments = self._reservation(facts, summary)
            elif helper is Helper.CREATE_PAYMENT_SESSION:
                key, arguments = self._payment_session(facts, summary)
            elif helper is Helper.SET_RESERVATION_PAID:
                key, arguments = self._set_paid(context, facts, summary)
            else:
                key, arguments = self._post_charge(facts, summary, target)
        if key is not None and not await self.store.claim(context.hotel_id, key):
            raise GateRefused(GateReason.DUPLICATE, "write already claimed")
        permit = Permit(helper, context.hotel_id, context.session_id, arguments, key)
        return replace(permit, approved=approved)

    def _reservation(
        self, facts: OrderFacts, summary: Summary
    ) -> tuple[str, dict[str, Any]]:
        if summary.rechecked_version != summary.version:
            raise GateRefused(GateReason.STATE, "re-check has not passed")
        if facts.reservation is not None:
            raise GateRefused(GateReason.STATE, "reservation already exists")
        arguments = {
            **summary.booking,
            "total": summary.total,
            "currency": summary.currency,
            "status": ReservationStatus.TENTATIVE.value,
            "orderReference": facts.order_reference,
        }
        return f"reservation:{facts.order_reference}", arguments

    def _payment_session(
        self, facts: OrderFacts, summary: Summary
    ) -> tuple[str, dict[str, Any]]:
        reservation = facts.reservation
        if summary.rechecked_version != summary.version:
            raise GateRefused(GateReason.STATE, "re-check has not passed")
        if reservation is None or reservation.status != ReservationStatus.TENTATIVE:
            raise GateRefused(GateReason.STATE, "no Tentative reservation")
        if facts.payment_sessions >= MAX_PAYMENT_SESSIONS:
            raise GateRefused(GateReason.STATE, "payment session cap reached")
        if facts.payment_sessions and not facts.last_session_expired:
            raise GateRefused(GateReason.STATE, "previous session has not expired")
        if not facts.redirect_url or not facts.customer_info:
            raise GateRefused(GateReason.STATE, "guest details are incomplete")
        arguments = {
            "amount": summary.total,
            "currency": summary.currency,
            "orderId": reservation.reservation_id,
            "customerInfo": dict(facts.customer_info),
            "redirectUrl": facts.redirect_url,
        }
        number = facts.payment_sessions + 1
        return f"payment_session:{facts.order_reference}:{number}", arguments

    def _set_paid(
        self, context: SessionContext, facts: OrderFacts, summary: Summary
    ) -> tuple[str, dict[str, Any]]:
        if not self.paid_write_enabled:
            raise GateRefused(GateReason.DISABLED, "Paid write is off (O-54, O-56)")
        reservation, result = facts.reservation, facts.payment_result
        if reservation is None or reservation.status != ReservationStatus.TENTATIVE:
            raise GateRefused(GateReason.STATE, "reservation is not Tentative")
        if (
            result is None
            or not result.verified
            or result.session_id != context.session_id
            or result.order_id != reservation.reservation_id
            or result.amount != summary.total
            or result.currency != summary.currency
        ):
            raise GateRefused(GateReason.STATE, "no matching verified payment")
        arguments = {
            "reservationId": reservation.reservation_id,
            "status": ReservationStatus.PAID.value,
        }
        return f"paid:{facts.order_reference}", arguments

    def _post_charge(
        self, facts: OrderFacts, summary: Summary, target: WriteTarget
    ) -> tuple[str, dict[str, Any]]:
        reservation = facts.reservation
        if reservation is None or reservation.status != ReservationStatus.PAID:
            raise GateRefused(GateReason.STATE, "reservation is not Paid")
        upsell = next(
            (u for u in summary.upsells if u.package_id == target.package_id), None
        )
        if upsell is None:
            raise GateRefused(GateReason.STATE, "package not in confirmed summary")
        if upsell.package_id in reservation.charged_packages:
            raise GateRefused(GateReason.DUPLICATE, "charge already on reservation")
        ids = {
            "reservationDetailId": reservation.detail_id,
            "reservationMasterId": reservation.master_id,
            "nameId": reservation.name_id,
            "hotelCode": reservation.hotel_code,
        }
        if any(value is None for value in ids.values()):
            raise GateRefused(GateReason.STATE, "reservation ids are incomplete")
        arguments = {
            **ids,
            "amount": upsell.amount,
            "currency": upsell.currency,
            "remarks": upsell.remarks,
            "accountId": upsell.account_id,
        }
        return f"charge:{facts.order_reference}:{upsell.package_id}", arguments

    async def _email(
        self, context: SessionContext, governed: bool, target: WriteTarget
    ) -> tuple[str | None, dict[str, Any]]:
        kind = target.email_type
        if kind is None:
            raise GateRefused(GateReason.STATE, "email type is required")
        # A governed (G) component never writes without a recorded approval.
        if governed:
            self._approved(context, await self._order(context, target.order_reference))
        email = await self.store.email(context.hotel_id, context.session_id)
        key: str | None = None
        recipient = email.verified_email
        if kind is EmailType.OTP:
            recipient = email.otp_email
        elif kind is EmailType.RECOVERY:
            if not email.marketing_consent:
                raise GateRefused(GateReason.STATE, "no marketing consent")
        elif kind in (EmailType.CONFIRMATION, EmailType.PAYMENT_REMINDER):
            facts = await self._order(context, target.order_reference)
            wanted = (
                ReservationStatus.PAID
                if kind is EmailType.CONFIRMATION
                else ReservationStatus.TENTATIVE
            )
            if facts.reservation is None or facts.reservation.status != wanted:
                raise GateRefused(GateReason.STATE, f"reservation is not {wanted}")
        elif kind is EmailType.HOTEL_ALERT:
            facts = await self._order(context, target.order_reference)
            if target.alert_trigger not in facts.alert_triggers:
                raise GateRefused(GateReason.STATE, "no recorded payment trigger")
            recipient = email.notification_email
            key = f"alert:{facts.order_reference}:{target.alert_trigger}"
        if not recipient:
            raise GateRefused(GateReason.STATE, "no recipient on record")
        return key, {"recipient": recipient, "template": kind.value}

    async def _record(
        self, caller_id: str, helper: Helper, refused: GateRefused
    ) -> None:
        context = get_optional_session_context()
        refusal = Refusal(
            context.hotel_id if context else None,
            context.session_id if context else None,
            context.trace_id if context else None,
            caller_id,
            helper,
            refused.reason,
            refused.detail,
        )
        logger.warning(
            "gate refused trace_id=%s caller=%s helper=%s reason=%s detail=%s",
            refusal.trace_id or "-",
            caller_id,
            int(helper),
            refused.reason.value,
            refused.detail,
        )
        if self.recorder is not None:
            await self.recorder(refusal)
