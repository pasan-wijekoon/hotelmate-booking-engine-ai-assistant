from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Optional

from bson.decimal128 import Decimal128
from pydantic import Field, field_validator

from backend.models.common import MongoBaseModel, PyObjectId


class BookingFlowStep(str, Enum):
    SUMMARY_SHOWN = "summary_shown"
    CONFIRMED = "confirmed"
    RECHECKED = "rechecked"
    TENTATIVE_BOOKED = "tentative_booked"
    PAID = "paid"
    BOOKED = "booked"


class PaymentStatus(str, Enum):
    NONE = "none"
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"


class RecoveryStatus(str, Enum):
    NONE = "none"
    PAID_NO_BOOKING = "paid_no_booking"
    PAID_NOT_CONFIRMED = "paid_not_confirmed"
    UNPAID_TENTATIVE = "unpaid_tentative"
    RESOLVED = "resolved"


class SharedState(MongoBaseModel):
    """What the guest has chosen so far. Written through tools only."""

    language: Optional[str] = Field(default=None, description="BCP-47 language tag of the last guest message")
    check_in: Optional[datetime] = Field(default=None, description="Check-in date")
    check_out: Optional[datetime] = Field(default=None, description="Check-out date")
    adults: Optional[int] = Field(default=None, ge=1)
    children: Optional[int] = Field(default=None, ge=0)
    room_type_id: Optional[int] = Field(default=None, description="Selected room type ID from PMS")
    room_type: Optional[str] = Field(default=None, description="Selected room type name")
    rate_plan_id: Optional[int] = Field(default=None, description="Rate plan chosen from the PMS")
    meal_plan_id: Optional[int] = Field(default=None, description="Selected meal plan ID from PMS")
    meal_plan: Optional[str] = Field(default=None, description="Selected meal plan name")
    offered_rate_plan_ids: list[int] = Field(default_factory=list, description="Current residency-matched PMS rate-plan offers")
    offered_meal_plan_ids: list[int] = Field(default_factory=list, description="Current PMS meal-plan offers")
    residency: Optional[str] = Field(default=None, description="'local' for Sri Lanka; 'foreign' for all other countries")
    country: Optional[str] = Field(default=None, description="Guest's country used to derive residency")
    guest_name: Optional[str] = Field(default=None, description="Personal data — masked to model")
    guest_email: Optional[str] = Field(default=None, description="Personal data — masked to model")
    guest_phone: Optional[str] = Field(default=None, description="Personal data — masked to model")
    selected_package_ids: list[int] = Field(
        default_factory=list,
        description="PMS package IDs selected for the current booking",
    )
    availability_suggestion_round: int = Field(
        default=0,
        ge=0,
        description="Number of availability-suggestion searches used in this booking flow",
    )
    verified_availability: Optional[dict[str, Any]] = Field(
        default=None,
        description="Short-lived exact availability verification for rate and meal tools",
    )


class BookingFlow(MongoBaseModel):
    """
    Money and booking steps. Written only by system tools and the background
    payment job, never by an agent's own decision.
    """

    step: Optional[BookingFlowStep] = Field(default=None)
    quote_amount: Optional[Decimal] = Field(default=None, description="Decimal128 in MongoDB")
    currency_code: Optional[str] = Field(default=None, description="Three-letter currency code for the booking quote")
    summary: Optional[dict[str, Any]] = Field(default=None, description="Canonical server-built booking summary")
    quote_expires_at: Optional[datetime] = Field(default=None)
    confirmed_at: Optional[datetime] = Field(default=None)
    summary_hash: Optional[str] = Field(default=None, description="Confirmation token derived from summary")
    payment_status: PaymentStatus = Field(default=PaymentStatus.NONE)
    payment_ref: Optional[str] = Field(default=None, description="PayPlus reference")
    idempotency_key: Optional[str] = Field(
        default=None,
        description="Unique key — stops a repeated request from creating a second booking",
    )
    pms_reservation_id: Optional[str] = Field(default=None, description="PMS reservation record ID")
    pms_reservation_no: Optional[str] = Field(default=None, description="PMS customer reservation number")
    pms_booking_id: Optional[str] = Field(default=None, description="Legacy alias for reservation ID")
    recovery_status: RecoveryStatus = Field(default=RecoveryStatus.NONE)

    @field_validator("quote_amount", mode="before")
    @classmethod
    def normalize_quote_amount(cls, value: Any) -> Optional[Decimal]:
        if value is None:
            return None
        if isinstance(value, Decimal128):
            value = value.to_decimal()
        try:
            amount = Decimal(str(value))
        except (ArithmeticError, TypeError, ValueError) as exc:
            raise ValueError("quote_amount must be a valid decimal amount.") from exc
        if not amount.is_finite():
            raise ValueError("quote_amount must be finite.")
        return amount


class AgentState(MongoBaseModel):
    """
    One document per chat session.
    Shared state read and written by the coordinator and every agent it calls.
    Safe updates use optimistic locking via the `version` field.
    """

    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    session_id: str = Field(..., description="Reference to chat_sessions.session_id")
    hotel_id: int = Field(..., description="Reference to chat_sessions.hotel_id")
    shared: SharedState = Field(default_factory=SharedState)
    booking_flow: BookingFlow = Field(default_factory=BookingFlow)
    trace: list[dict[str, Any]] = Field(default_factory=list)
    version: int = Field(
        default=1,
        ge=1,
        description="Optimistic lock counter — raised by 1 on every write",
    )
    updated_by: Optional[str] = Field(
        default=None,
        description="Name of the agent or background job that wrote last",
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
    )


class AgentStateCreate(MongoBaseModel):
    """Minimal payload to create a new agent state document."""

    session_id: str
    hotel_id: int