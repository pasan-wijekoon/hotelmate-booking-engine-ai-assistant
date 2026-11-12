from datetime import datetime, timezone
from typing import Optional
from pydantic import BaseModel, Field
from backend.models.common import MongoBaseModel, PyObjectId


class AuditLog(MongoBaseModel):
    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    hotel_id: int = Field(..., description="Hotel ID")
    action: str = Field(..., min_length=1, description="Description of the action performed")
    actor_ip_address: str = Field(..., description="IP address of the actor")
    actor_email_address: str = Field(..., description="Email address of the actor")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when event occurred",
    )


class AuditLogCreate(BaseModel):
    hotel_id: int
    action: str
    actor_ip_address: str
    actor_email_address: str


class AuditLogResponse(AuditLog):
    pass
