"""Server-side records the action gate decides from.

A caller names *what* it wants to act on. Approvals, amounts and recipients are
always read through `GateStore`, never taken from the caller or a model.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol


class ApprovalSource(StrEnum):
    """Only events recorded by the widget or control panel count (P-28)."""

    WIDGET_BUTTON = "widget_button"
    TYPED_YES = "typed_yes"  # matched by code, booking summary only (D-64)
    CONTROL_PANEL = "control_panel"


class ReservationStatus(StrEnum):
    TENTATIVE = "Tentative"
    PAID = "Paid"
    OTHER = "Other"


class EmailType(StrEnum):
    OTP = "otp"
    CONFIRMATION = "confirmation"
    TRANSCRIPT = "transcript"
    PAYMENT_REMINDER = "payment_reminder"
    RECOVERY = "recovery"  # marketing: needs consent
    HOTEL_ALERT = "hotel_alert"


class AlertTrigger(StrEnum):
    UNPAID_AFTER_RETRY_WINDOW = "unpaid_after_retry_window"
    PAID_NOT_BOOKED = "paid_not_booked"
    PAYMENT_UNVERIFIED = "payment_unverified"


@dataclass(frozen=True, slots=True)
class Approval:
    object_id: str
    version: int
    source: ApprovalSource
    hotel_id: int
    session_id: str
    event_id: str


@dataclass(frozen=True, slots=True)
class Upsell:
    package_id: str
    amount: Decimal
    currency: str
    account_id: int
    remarks: str


@dataclass(frozen=True, slots=True)
class Summary:
    summary_id: str
    version: int
    total: Decimal
    currency: str
    booking: dict[str, Any]  # rooms, dates, rate plans, amounts
    upsells: tuple[Upsell, ...] = ()
    # Version that passed the pre-commit re-check (BL-11 step 4).
    rechecked_version: int | None = None


@dataclass(frozen=True, slots=True)
class Reservation:
    """As read from the PMS just before the write."""

    reservation_id: int
    status: ReservationStatus
    detail_id: int | None = None
    master_id: int | None = None
    name_id: int | None = None
    hotel_code: str | None = None
    charged_packages: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class PaymentResult:
    """An authenticated server-side result. A browser return is never one."""

    verified: bool
    order_id: int
    amount: Decimal
    currency: str
    session_id: str


@dataclass(frozen=True, slots=True)
class OrderFacts:
    order_reference: str
    summary: Summary | None = None
    approval: Approval | None = None
    reservation: Reservation | None = None
    payment_result: PaymentResult | None = None
    payment_sessions: int = 0
    last_session_expired: bool = False
    customer_info: dict[str, Any] = field(default_factory=dict)
    redirect_url: str | None = None
    alert_triggers: frozenset[AlertTrigger] = frozenset()


@dataclass(frozen=True, slots=True)
class EmailFacts:
    verified_email: str | None = None
    otp_email: str | None = None  # address being verified
    marketing_consent: bool = False
    notification_email: str | None = None


class GateStore(Protocol):
    """Every method is scoped by hotel. Claims and counters must be atomic."""

    async def order(
        self, hotel_id: int, session_id: str, order_reference: str
    ) -> OrderFacts | None: ...

    async def email(self, hotel_id: int, session_id: str) -> EmailFacts: ...

    async def claim(self, hotel_id: int, key: str) -> bool:
        """Insert the key; False if it already exists."""
        ...

    async def release(self, hotel_id: int, key: str) -> None: ...

    async def reserve_candidates(
        self, hotel_id: int, session_id: str, count: int, limit: int
    ) -> bool:
        """Add `count` to the session total unless it would pass `limit`."""
        ...
