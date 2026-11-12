from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field
from backend.models.common import MongoBaseModel, PyObjectId


class BookingStep(str, Enum):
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


class AgentState(MongoBaseModel):
    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    session_id: str = Field(..., description="Reference to chat_sessions.session_id")
    hotel_id: int = Field(..., description="Reference to chat_sessions.hotel_id")
    step: BookingStep = Field(
        default=BookingStep.SUMMARY_SHOWN,
        description="Current booking pipeline step"
    )
    quote_amount: Decimal = Field(..., description="Quoted amount in decimal")
    quote_expires_at: Optional[datetime] = Field(
        default=None,
        description="Expiration timestamp of current quote"
    )
    confirmed_at: Optional[datetime] = Field(
        default=None,
        description="Timestamp when quote was confirmed"
    )
    payment_status: PaymentStatus = Field(
        default=PaymentStatus.NONE,
        description="Payment status from PayPlus"
    )
    payment_ref: Optional[str] = Field(
        default=None,
        description="PayPlus payment reference"
    )
    idempotency_key: str = Field(
        ...,
        min_length=1,
        description="Unique key stopping repeated requests from creating duplicate bookings"
    )
    pms_booking_id: Optional[str] = Field(
        default=None,
        description="Set only when the PMS confirms the booking"
    )
    recovery_status: RecoveryStatus = Field(
        default=RecoveryStatus.NONE,
        description="Indicates edge case status (e.g. paid_no_booking)"
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Last update timestamp"
    )


class AgentStateCreate(BaseModel):
    session_id: str
    hotel_id: int
    step: BookingStep = BookingStep.SUMMARY_SHOWN
    quote_amount: Decimal
    quote_expires_at: Optional[datetime] = None
    confirmed_at: Optional[datetime] = None
    payment_status: PaymentStatus = PaymentStatus.NONE
    payment_ref: Optional[str] = None
    idempotency_key: str
    pms_booking_id: Optional[str] = None
    recovery_status: RecoveryStatus = RecoveryStatus.NONE


class AgentStateUpdate(BaseModel):
    step: Optional[BookingStep] = None
    quote_amount: Optional[Decimal] = None
    quote_expires_at: Optional[datetime] = None
    confirmed_at: Optional[datetime] = None
    payment_status: Optional[PaymentStatus] = None
    payment_ref: Optional[str] = None
    pms_booking_id: Optional[str] = None
    recovery_status: Optional[RecoveryStatus] = None


class AgentStateResponse(AgentState):
    pass
