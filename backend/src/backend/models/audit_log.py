from datetime import datetime, timezone
from typing import Optional
from typing import Any

from pydantic import Field

from backend.models.common import MongoBaseModel, PyObjectId


class AuditLog(MongoBaseModel):
    """
    One document per audit event (append-only).

    Authentication is managed entirely by the HotelMate PMS, so there is no
    local users collection. `actor_email_address` is copied from the PMS token
    at the time of the event — it is a plain string with no foreign-key reference.
    """

    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    hotel_id: int = Field(..., description="Hotel this event belongs to")
    action: str = Field(..., description="Human-readable description of what was done")
    response_payload: dict[str, Any] | None = None
    actor_ip_address: str = Field(..., description="IP address of the actor")
    actor_email_address: str = Field(
        ...,
        description="Email from the PMS token — plain string, no FK to a user store",
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When the event occurred",
    )


class AuditLogCreate(MongoBaseModel):
    """Payload used to append a new audit event."""

    hotel_id: int
    action: str
    response_payload: dict[str, Any] | None = None
    actor_ip_address: str
    actor_email_address: str
