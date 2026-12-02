from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from backend.models.common import MongoBaseModel, PyObjectId


class MessageRole(str, Enum):
    GUEST = "guest"
    ASSISTANT = "assistant"


class CoordinatorStatus(str, Enum):
    STARTING = "starting"
    RUNNING = "running"
    IDLE = "idle"
    STOPPED = "stopped"
    FAILED = "failed"


class ChatMessage(BaseModel):
    """One message in the chat history (embedded in ChatSession)."""

    role: MessageRole = Field(..., description="Role of the sender: guest or assistant")
    content: str = Field(..., description="Masked chat text")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when message was created",
    )


class ChatSession(MongoBaseModel):
    """
    One document per chat.

    Holds the chat history, coordinator process state, and the guest's rating.
    The backend creates the document and starts the coordinator process when the
    guest sends the first message. The same process then answers every later
    message of that chat.
    """

    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    session_id: str = Field(..., min_length=1, description="UUID string representing the session")
    hotel_id: int = Field(..., description="Hotel this chat belongs to")
    email: Optional[str] = Field(
        default=None,
        description="Guest contact email associated with this chat session",
    )
    started_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when chat session started",
    )
    coordinator_pid: Optional[int] = Field(
        default=None,
        description="OS process ID of this chat's coordinator. Valid only on the host that started it",
    )
    coordinator_host: Optional[str] = Field(
        default=None,
        description="Hostname of the machine where the coordinator process is executing",
    )
    coordinator_status: CoordinatorStatus = Field(
        default=CoordinatorStatus.STOPPED,
        description="starting | running | idle | stopped | failed",
    )
    last_active_at: Optional[datetime] = Field(
        default=None,
        description="Updated on every guest message — used to stop idle processes",
    )
    rating: Optional[int] = Field(
        default=None,
        ge=1,
        le=5,
        description="Guest rating 1–5. Set once when the guest rates; null until then",
    )
    rating_comment: Optional[str] = Field(
        default=None,
        description="Optional free text from the guest — masked like chat messages",
    )
    rated_at: Optional[datetime] = Field(
        default=None,
        description="Timestamp when the guest submitted their rating",
    )
    messages: list[ChatMessage] = Field(
        default_factory=list,
        description="Chat message history (guest + assistant turns only)",
    )


class ChatSessionCreate(BaseModel):
    """Payload to create a new chat session."""

    session_id: str = Field(..., min_length=1)
    hotel_id: int
    email: str = Field(..., min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    started_at: Optional[datetime] = None
    messages: Optional[list[ChatMessage]] = Field(default_factory=list)


class ChatMessageCreate(BaseModel):
    """Payload to append one message to a session."""

    role: MessageRole
    content: str


class ChatSessionResponse(ChatSession):
    """Read-only projection returned by the API."""
    pass
