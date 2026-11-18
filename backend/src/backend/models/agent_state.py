from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import Field

from backend.models.common import MongoBaseModel, PyObjectId


class BookingFlowStep(str, Enum):
    SUMMARY_SHOWN = "summary_shown"
    CONFIRMED = "confirmed"
    RECHECKED = "rechecked"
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
    RESOLVED = "resolved"


class SharedState(MongoBaseModel):
    """What the guest has chosen so far. Written through tools only."""

    check_in: Optional[datetime] = Field(default=None, description="Check-in date")
    check_out: Optional[datetime] = Field(default=None, description="Check-out date")
    adults: Optional[int] = Field(default=None, ge=1)
    children: Optional[int] = Field(default=None, ge=0)
    room_type: Optional[str] = Field(default=None)
    meal_plan: Optional[str] = Field(default=None)
    rate_plan_id: Optional[str] = Field(default=None, description="Rate plan chosen from the PMS")
    guest_name: Optional[str] = Field(default=None, description="Personal data — follows retention policy")
    guest_email: Optional[str] = Field(default=None, description="Personal data — follows retention policy")
    selected_package_ids: list[int] = Field(
        default_factory=list,
        description="PMS package IDs selected for the current booking",
    )


class BookingFlow(MongoBaseModel):
    """
    Money and booking steps. Written only by system tools and the background
    payment job, never by an agent's own decision.
    """

    step: Optional[BookingFlowStep] = Field(default=None)
    quote_amount: Optional[Decimal] = Field(default=None, description="Decimal128 in MongoDB")
    quote_expires_at: Optional[datetime] = Field(default=None)
    confirmed_at: Optional[datetime] = Field(default=None)
    payment_status: PaymentStatus = Field(default=PaymentStatus.NONE)
    payment_ref: Optional[str] = Field(default=None, description="PayPlus reference")
    idempotency_key: Optional[str] = Field(
        default=None,
        description="Unique key — stops a repeated request from creating a second booking",
    )
    pms_booking_id: Optional[str] = Field(default=None, description="Set only when the PMS confirms the booking")
    recovery_status: RecoveryStatus = Field(default=RecoveryStatus.NONE)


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
