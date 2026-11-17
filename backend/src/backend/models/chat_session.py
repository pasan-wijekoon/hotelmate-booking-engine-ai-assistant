from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field
from backend.models.common import MongoBaseModel, PyObjectId


class MessageRole(str, Enum):
    GUEST = "guest"
    ASSISTANT = "assistant"


class ChatMessage(BaseModel):
    role: MessageRole = Field(..., description="Role of the sender: guest or assistant")
    content: str = Field(..., description="Masked chat text")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when message was created",
    )


class ChatSession(MongoBaseModel):
    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    session_id: str = Field(..., min_length=1, description="UUID string representing the session")
    hotel_id: int = Field(..., description="Hotel ID")
    started_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when chat session started",
    )
    messages: list[ChatMessage] = Field(default_factory=list, description="Chat message history")
    coordinator: Optional[dict] = Field(default=None, description="Coordinator OS process metadata")
    rating: Optional[int] = Field(default=None, ge=1, le=5, description="Guest rating from 1 to 5 stars")
    rated_at: Optional[datetime] = Field(default=None, description="Timestamp when guest submitted rating")


class ChatSessionCreate(BaseModel):
    session_id: str = Field(..., min_length=1)
    hotel_id: int
    started_at: Optional[datetime] = None
    messages: Optional[list[ChatMessage]] = Field(default_factory=list)


class ChatMessageCreate(BaseModel):
    role: MessageRole
    content: str


class ChatSessionResponse(ChatSession):
    pass
