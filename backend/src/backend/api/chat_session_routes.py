from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.database.database import db_manager
from backend.models.chat_session import MessageRole
from backend.service.chat_session_service import (
    upsert_chat_session,
    append_message_to_session,
    get_chat_sessions,
    get_chat_session_by_id,
    delete_chat_session,
    rate_chat_session,
)

router = APIRouter(prefix="/api/chat-sessions", tags=["Chat Sessions"])


class MessagePayload(BaseModel):
    role: str = Field(..., description="Role: guest/user or assistant/bot")
    content: Optional[str] = None
    text: Optional[str] = None
    created_at: Optional[datetime] = None
    t: Optional[int] = None


class SessionUpsertRequest(BaseModel):
    hotel_id: int
    started_at: Optional[datetime] = None
    messages: Optional[List[MessagePayload]] = Field(default_factory=list)
    email: Optional[str] = Field(
        default=None,
        min_length=3,
        max_length=254,
        pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$",
    )


class SessionCreateRequest(SessionUpsertRequest):
    session_id: str = Field(..., min_length=1)
    email: str = Field(
        ...,
        min_length=3,
        max_length=254,
        pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$",
    )


class SessionEmailRequest(BaseModel):
    hotel_id: int
    email: str = Field(
        ...,
        min_length=3,
        max_length=254,
        pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$",
    )


class MessageAppendRequest(BaseModel):
    hotel_id: int
    role: str = Field(..., description="Role: guest or assistant")
    content: Optional[str] = None
    text: Optional[str] = None
    created_at: Optional[datetime] = None
    t: Optional[int] = None


class SessionRatingRequest(BaseModel):
    hotel_id: int
    rating: int = Field(..., ge=1, le=5)
    rating_comment: Optional[str] = Field(default=None, max_length=2000)


def _get_db():
    if db_manager.db is None:
        raise HTTPException(status_code=503, detail="Database connection is not available.")
    return db_manager.db


@router.post("")
async def create_session(payload: SessionCreateRequest):
    """Create a new chat session."""
    db = _get_db()
    existing = await get_chat_session_by_id(db, payload.hotel_id, payload.session_id)
    if existing:
        raise HTTPException(status_code=409, detail="Chat session already exists.")
    messages_data = [m.model_dump() for m in payload.messages] if payload.messages else []
    result = await upsert_chat_session(
        db,
        payload.hotel_id,
        payload.session_id,
        payload.started_at,
        messages_data,
        payload.email,
    )
    return {"success": True, "session": result}


@router.put("/{session_id}")
async def sync_session(session_id: str, payload: SessionUpsertRequest):
    """
    Upserts a chat session and optionally synchronizes all messages for that session.
    """
    db = _get_db()
    messages_data = [m.model_dump() for m in payload.messages] if payload.messages else []
    result = await upsert_chat_session(
        db=db,
        hotel_id=payload.hotel_id,
        session_id=session_id,
        started_at=payload.started_at,
        messages=messages_data,
        email=payload.email,
    )
    return {"success": True, "session": result}


@router.put("/{session_id}/email")
async def update_session_email(session_id: str, payload: SessionEmailRequest):
    """Create or update a session's guest contact email without replacing its messages."""
    result = await upsert_chat_session(
        db=_get_db(),
        hotel_id=payload.hotel_id,
        session_id=session_id,
        email=payload.email,
    )
    return {"success": True, "session": result}


@router.post("/{session_id}/messages")
async def append_message(session_id: str, payload: MessageAppendRequest):
    """
    Appends a new message to an existing or new session.
    """
    db = _get_db()
    content = payload.content or payload.text or ""
    if not content.strip():
        raise HTTPException(status_code=400, detail="Message content cannot be empty.")

    created_at = payload.created_at
    if not created_at and payload.t:
        created_at = datetime.fromtimestamp(payload.t / 1000.0, tz=timezone.utc)

    result = await append_message_to_session(
        db=db,
        hotel_id=payload.hotel_id,
        session_id=session_id,
        role=payload.role,
        content=content,
        created_at=created_at,
    )
    return {"success": True, "session": result}


@router.post("/{session_id}/rating")
async def submit_rating(session_id: str, payload: SessionRatingRequest):
    result = await rate_chat_session(
        _get_db(), payload.hotel_id, session_id, payload.rating, payload.rating_comment
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    if result is False:
        raise HTTPException(status_code=409, detail="This chat session has already been rated.")
    return {"success": True, "session": result}


@router.get("")
async def list_sessions(
    hotel_id: int = Query(..., description="Hotel ID"),
    limit: int = Query(50, ge=1, le=200),
    skip: int = Query(0, ge=0),
):
    """
    Retrieves all chat sessions for a specific hotel, sorted latest first.
    """
    db = _get_db()
    sessions = await get_chat_sessions(db=db, hotel_id=hotel_id, limit=limit, skip=skip)
    return {"sessions": sessions, "count": len(sessions)}


@router.get("/{session_id}")
async def get_session(
    session_id: str,
    hotel_id: int = Query(..., description="Hotel ID"),
):
    """
    Retrieves details and message history of a specific session.
    """
    db = _get_db()
    session = await get_chat_session_by_id(db=db, hotel_id=hotel_id, session_id=session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    return {"session": session}


@router.delete("/{session_id}")
async def remove_session(
    session_id: str,
    hotel_id: int = Query(..., description="Hotel ID"),
):
    """
    Deletes a chat session from database.
    """
    db = _get_db()
    deleted = await delete_chat_session(db=db, hotel_id=hotel_id, session_id=session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    return {"success": True, "session_id": session_id}
