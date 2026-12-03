from datetime import datetime, timezone
import logging
from typing import List, Optional
from backend.models.chat_session import ChatMessage, ChatSession, MessageRole
from backend.models.documents import AgentStateDocument, ChatSessionDocument, document_dict
from backend.service.transcript_service import mask_sensitive_info

logger = logging.getLogger(__name__)

COLLECTION_NAME = "chat_sessions"


def _format_db_session(doc: dict) -> dict:
    """Format MongoDB document into a serialized dictionary matching ChatSession."""
    if not doc:
        return {}
    if "_id" in doc:
        doc["_id"] = str(doc["_id"])
    return doc




async def upsert_chat_session(
    db: object,
    hotel_id: int,
    session_id: str,
    started_at: Optional[datetime] = None,
    messages: Optional[List[dict]] = None,
    email: Optional[str] = None,
) -> dict:
    """
    Creates or updates a chat session for a given hotel and session_id.
    Masks message content before saving.
    """
    started = started_at or datetime.now(timezone.utc)

    db_messages = []
    if messages:
        for m in messages:
            role = m.get("role", MessageRole.GUEST.value)
            if role in ("user", "guest"):
                mapped_role = MessageRole.GUEST
            else:
                mapped_role = MessageRole.ASSISTANT

            created = m.get("created_at") or m.get("t")
            if isinstance(created, (int, float)):
                created_dt = datetime.fromtimestamp(created / 1000.0, tz=timezone.utc)
            elif isinstance(created, str):
                try:
                    created_dt = datetime.fromisoformat(created)
                except Exception:
                    created_dt = datetime.now(timezone.utc)
            elif isinstance(created, datetime):
                created_dt = created
            else:
                created_dt = datetime.now(timezone.utc)

            content = mask_sensitive_info(m.get("content") or m.get("text") or "")
            db_messages.append(
                {
                    "role": mapped_role.value,
                    "content": content,
                    "created_at": created_dt,
                }
            )

    doc = await ChatSessionDocument.find_one({"hotel_id": hotel_id, "session_id": session_id})
    if doc is None:
        doc = ChatSessionDocument(
            hotel_id=hotel_id,
            session_id=session_id,
            started_at=started,
            email=email,
        )
    elif email is not None:
        doc.email = email
    if db_messages:
        doc.messages = [ChatMessage.model_validate(message) for message in db_messages]
    await doc.save()
    return _format_db_session(document_dict(doc))


async def append_message_to_session(
    db: object,
    hotel_id: int,
    session_id: str,
    role: str,
    content: str,
    created_at: Optional[datetime] = None,
) -> dict:
    """
    Appends a new message to the chat session document.
    Upserts the session if it does not exist yet.
    """
    now = datetime.now(timezone.utc)
    msg_created = created_at or now

    if role in ("user", "guest", MessageRole.GUEST.value):
        mapped_role = MessageRole.GUEST
    else:
        mapped_role = MessageRole.ASSISTANT

    masked_content = mask_sensitive_info(content)

    new_message = {
        "role": mapped_role.value,
        "content": masked_content,
        "created_at": msg_created,
    }

    # Ensure document exists and push message
    doc = await ChatSessionDocument.find_one({"hotel_id": hotel_id, "session_id": session_id})
    if doc is None:
        doc = ChatSessionDocument(hotel_id=hotel_id, session_id=session_id, started_at=now)
    doc.messages.append(ChatMessage.model_validate(new_message))
    await doc.save()
    return _format_db_session(document_dict(doc))


async def get_chat_sessions(
    db: object,
    hotel_id: int,
    limit: int = 50,
    skip: int = 0,
) -> List[dict]:
    """Retrieve chat sessions for a specific hotel, sorted by started_at descending."""
    docs = await ChatSessionDocument.find({"hotel_id": hotel_id}).sort(-ChatSessionDocument.started_at).skip(skip).limit(limit).to_list()
    return [_format_db_session(document_dict(d)) for d in docs]


async def get_chat_session_by_id(
    db: object,
    hotel_id: int,
    session_id: str,
) -> Optional[dict]:
    """Retrieve a single chat session by session_id and hotel_id."""
    doc = await ChatSessionDocument.find_one({"hotel_id": hotel_id, "session_id": session_id})
    if not doc:
        return None
    return _format_db_session(document_dict(doc))


async def delete_chat_session(
    db: object,
    hotel_id: int,
    session_id: str,
) -> bool:
    """Delete a chat session and its related agent state."""
    doc = await ChatSessionDocument.find_one({"hotel_id": hotel_id, "session_id": session_id})
    if doc is None:
        return False
    await doc.delete()
    state_doc = await AgentStateDocument.find_one({"hotel_id": hotel_id, "session_id": session_id})
    if state_doc is not None:
        await state_doc.delete()
    return True


async def rate_chat_session(
    db: object, hotel_id: int, session_id: str, rating: int, rating_comment: str | None = None
):
    doc = await ChatSessionDocument.find_one({"hotel_id": hotel_id, "session_id": session_id, "rating": None})
    if doc is not None:
        doc.rating = rating
        doc.rating_comment = rating_comment.strip() if rating_comment and rating_comment.strip() else None
        doc.rated_at = datetime.now(timezone.utc)
        await doc.save()
        return await get_chat_session_by_id(db, hotel_id, session_id)
    existing = await ChatSessionDocument.find_one({"hotel_id": hotel_id, "session_id": session_id})
    return False if existing else None
