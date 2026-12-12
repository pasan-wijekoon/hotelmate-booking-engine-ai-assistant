"""Pure payment session, callback binding, trusted verification, and alert rules (BL-12, BL-13, BL-14)."""

from dataclasses import dataclass
from decimal import Decimal

from backend.gateway.facts import (
    AlertTrigger,
    OrderFacts,
    PaymentResult,
    Reservation,
    ReservationStatus,
    Summary,
)
from backend.helpers.models import HotelProfile, PaymentReturnEvent
from backend.workflows.booking.residency import HotelContactDetails, hotel_contact_details
from backend.workflows.booking.state import BookingState

MAX_PAYMENT_SESSIONS = 3
PAYMENT_SESSION_TTL_MINUTES = 30


@dataclass(frozen=True, slots=True)
class PaymentSessionPlan:
    allowed: bool
    payplus_order_id: int | None = None
    amount: Decimal | None = None
    currency: str | None = None
    ttl_minutes: int = PAYMENT_SESSION_TTL_MINUTES
    create_new_reservation: bool = False
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class CallbackBindingResult:
    bound: bool
    proves_payment: bool  # Always False (D-141)
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class HotelAlertPayload:
    dedupe_key: str
    trigger: AlertTrigger
    order_reference: str
    amount: Decimal
    currency: str
    message: str


@dataclass(frozen=True, slots=True)
class PaymentMatchDecision:
    matched: bool
    next_state: BookingState
    allow_paid_write: bool
    alert: HotelAlertPayload | None = None
    reason: str = ""


@dataclass(frozen=True, slots=True)
class OutOfScopeReply:
    allowed: bool
    message: str
    contact: HotelContactDetails


def evaluate_payment_session_creation(
    facts: OrderFacts,
    *,
    guest_tapped_new_link: bool = False,
    is_expiry_retry: bool = False,
) -> PaymentSessionPlan:
    """Enforce BL-12 rules for creating a PayPlus session (D-93, D-114, D-125, D-146)."""
    if facts.summary is None:
        return PaymentSessionPlan(allowed=False, reason="Confirmed summary is missing.")
    if facts.reservation is None:
        return PaymentSessionPlan(allowed=False, reason="Tentative reservation is missing.")
    if facts.reservation.status is not ReservationStatus.TENTATIVE:
        return PaymentSessionPlan(
            allowed=False,
            reason=f"Reservation status is {facts.reservation.status.value}, expected Tentative.",
        )
    if facts.payment_sessions >= MAX_PAYMENT_SESSIONS:
        return PaymentSessionPlan(
            allowed=False,
            reason=f"Maximum of {MAX_PAYMENT_SESSIONS} payment sessions reached.",
        )
    if is_expiry_retry and not guest_tapped_new_link:
        return PaymentSessionPlan(
            allowed=False,
            reason="New payment link after expiry requires guest tap (D-114).",
        )
    if facts.summary.total <= Decimal("0"):
        return PaymentSessionPlan(allowed=False, reason="Summary total must be positive.")

    return PaymentSessionPlan(
        allowed=True,
        payplus_order_id=facts.reservation.reservation_id,
        amount=facts.summary.total,
        currency=facts.summary.currency,
        ttl_minutes=PAYMENT_SESSION_TTL_MINUTES,
        create_new_reservation=False,
    )


def validate_return_callback(
    event: PaymentReturnEvent,
    *,
    expected_session_id: str,
    expected_order_reference: str,
    expected_reservation_id: int,
) -> CallbackBindingResult:
    """Bind browser return callback to session/order/reservation; never proves payment (D-141)."""
    if event.session_id != expected_session_id:
        return CallbackBindingResult(
            bound=False,
            proves_payment=False,
            reason="Callback session_id mismatch.",
        )
    if event.order_reference != expected_order_reference:
        return CallbackBindingResult(
            bound=False,
            proves_payment=False,
            reason="Callback order_reference mismatch.",
        )
    if event.reservation_id != expected_reservation_id:
        return CallbackBindingResult(
            bound=False,
            proves_payment=False,
            reason="Callback reservation_id mismatch.",
        )
    return CallbackBindingResult(bound=True, proves_payment=False)


def build_hotel_alert_payload(
    trigger: AlertTrigger,
    *,
    order_reference: str,
    amount: Decimal,
    currency: str,
    detail: str,
) -> HotelAlertPayload:
    """Plain-text one-way hotel alert email payload, keyed once per order+reason (D-78)."""
    return HotelAlertPayload(
        dedupe_key=f"{order_reference}:{trigger.value}",
        trigger=trigger,
        order_reference=order_reference,
        amount=amount,
        currency=currency,
        message=(
            f"HotelMate Alert [{trigger.value}] | Order: {order_reference} | "
            f"Amount: {amount} {currency} | {detail}"
        ),
    )


def evaluate_trusted_payment_result(
    result: PaymentResult | None,
    *,
    order_reference: str,
    summary: Summary,
    reservation: Reservation,
    session_id: str,
    reported_status: str = "unknown",
    paid_write_enabled: bool = False,
) -> PaymentMatchDecision:
    """Evaluate trusted server-side payment outcome against summary and reservation (BL-12, BL-13, O-54)."""
    if reported_status == "expired":
        alert = build_hotel_alert_payload(
            AlertTrigger.UNPAID_AFTER_RETRY_WINDOW,
            order_reference=order_reference,
            amount=summary.total,
            currency=summary.currency,
            detail="Payment link expired while reservation remains Tentative.",
        )
        return PaymentMatchDecision(
            matched=False,
            next_state=BookingState.UNPAID_HOTEL_ALERTED,
            allow_paid_write=False,
            alert=alert,
            reason="Payment link expired.",
        )

    if result is None or not result.verified:
        alert = build_hotel_alert_payload(
            AlertTrigger.PAYMENT_UNVERIFIED,
            order_reference=order_reference,
            amount=summary.total,
            currency=summary.currency,
            detail="No verified server-side payment proof available.",
        )
        next_state = (
            BookingState.STATUS_UNREADABLE
            if reported_status == "unreadable"
            else BookingState.NEEDS_HOTEL
        )
        return PaymentMatchDecision(
            matched=False,
            next_state=next_state,
            allow_paid_write=False,
            alert=alert,
            reason="Payment proof is unavailable or unverified.",
        )

    mismatches: list[str] = []
    if result.session_id != session_id:
        mismatches.append("session_id")
    if result.order_id != reservation.reservation_id:
        mismatches.append("order_id")
    if result.currency.strip().upper() != summary.currency.strip().upper():
        mismatches.append("currency")
    if result.amount != summary.total:
        mismatches.append("amount")
    if reservation.status is not ReservationStatus.TENTATIVE:
        mismatches.append("reservation_not_tentative")

    if mismatches:
        detail = f"Payment match check failed on: {', '.join(mismatches)}."
        alert = build_hotel_alert_payload(
            AlertTrigger.PAYMENT_UNVERIFIED,
            order_reference=order_reference,
            amount=summary.total,
            currency=summary.currency,
            detail=detail,
        )
        return PaymentMatchDecision(
            matched=False,
            next_state=BookingState.NEEDS_HOTEL,
            allow_paid_write=False,
            alert=alert,
            reason=detail,
        )

    return PaymentMatchDecision(
        matched=True,
        next_state=BookingState.PAID_VERIFIED,
        allow_paid_write=paid_write_enabled,
        reason="Trusted payment result matched session, order, currency, and amount.",
    )


def handle_paid_status_write_failure(
    *,
    order_reference: str,
    summary: Summary,
    detail: str,
) -> PaymentMatchDecision:
    """When trusted payment succeeded but PMS Paid PATCH failed (BL-13 step 4, D-66, D-78)."""
    alert = build_hotel_alert_payload(
        AlertTrigger.PAID_NOT_BOOKED,
        order_reference=order_reference,
        amount=summary.total,
        currency=summary.currency,
        detail=detail,
    )
    return PaymentMatchDecision(
        matched=True,
        next_state=BookingState.NEEDS_HOTEL,
        allow_paid_write=False,
        alert=alert,
        reason=detail,
    )


def modify_or_cancel_reply(profile: HotelProfile) -> OutOfScopeReply:
    """BL-14: Assistant does not modify or cancel bookings; return hotel contact details."""
    return OutOfScopeReply(
        allowed=False,
        message=(
            "I cannot modify or cancel an existing booking here. "
            "Please contact the hotel directly for assistance."
        ),
        contact=hotel_contact_details(profile),
    )
