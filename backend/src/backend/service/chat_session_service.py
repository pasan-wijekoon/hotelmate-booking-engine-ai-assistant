from datetime import datetime, timezone
import logging
from typing import List, Optional
from motor.motor_asyncio import AsyncIOMotorDatabase

from backend.models.chat_session import ChatMessage, ChatSession, MessageRole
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
    db: AsyncIOMotorDatabase,
    hotel_id: int,
    session_id: str,
    started_at: Optional[datetime] = None,
    messages: Optional[List[dict]] = None,
) -> dict:
    """
    Creates or updates a chat session for a given hotel and session_id.
    Masks message content before saving.
    """
    collection = db[COLLECTION_NAME]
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

    update_doc = {
        "$setOnInsert": {
            "hotel_id": hotel_id,
            "session_id": session_id,
            "started_at": started,
        }
    }
    if db_messages:
        update_doc["$set"] = {"messages": db_messages}

    await collection.update_one(
        {"hotel_id": hotel_id, "session_id": session_id},
        update_doc,
        upsert=True,
    )

    doc = await collection.find_one({"hotel_id": hotel_id, "session_id": session_id})
    return _format_db_session(doc)


async def append_message_to_session(
    db: AsyncIOMotorDatabase,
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
    collection = db[COLLECTION_NAME]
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
    await collection.update_one(
        {"hotel_id": hotel_id, "session_id": session_id},
        {
            "$setOnInsert": {
                "hotel_id": hotel_id,
                "session_id": session_id,
                "started_at": now,
            },
            "$push": {"messages": new_message},
        },
        upsert=True,
    )

    doc = await collection.find_one({"hotel_id": hotel_id, "session_id": session_id})
    return _format_db_session(doc)


async def get_chat_sessions(
    db: AsyncIOMotorDatabase,
    hotel_id: int,
    limit: int = 50,
    skip: int = 0,
) -> List[dict]:
    """Retrieve chat sessions for a specific hotel, sorted by started_at descending."""
    collection = db[COLLECTION_NAME]
    cursor = (
        collection.find({"hotel_id": hotel_id})
        .sort("started_at", -1)
        .skip(skip)
        .limit(limit)
    )
    docs = await cursor.to_list(length=limit)
    return [_format_db_session(d) for d in docs]


async def get_chat_session_by_id(
    db: AsyncIOMotorDatabase,
    hotel_id: int,
    session_id: str,
) -> Optional[dict]:
    """Retrieve a single chat session by session_id and hotel_id."""
    collection = db[COLLECTION_NAME]
    doc = await collection.find_one({"hotel_id": hotel_id, "session_id": session_id})
    if not doc:
        return None
    return _format_db_session(doc)


async def delete_chat_session(
    db: AsyncIOMotorDatabase,
    hotel_id: int,
    session_id: str,
) -> bool:
    """Delete a chat session."""
    collection = db[COLLECTION_NAME]
    result = await collection.delete_one({"hotel_id": hotel_id, "session_id": session_id})
    return result.deleted_count > 0


async def rate_chat_session(db: AsyncIOMotorDatabase, hotel_id: int, session_id: str, rating: int):
    collection = db[COLLECTION_NAME]
    result = await collection.update_one(
        {"hotel_id": hotel_id, "session_id": session_id, "rating": {"$exists": False}},
        {"$set": {"rating": rating, "rated_at": datetime.now(timezone.utc)}},
    )
    if result.modified_count:
        return await get_chat_session_by_id(db, hotel_id, session_id)
    existing = await collection.find_one({"hotel_id": hotel_id, "session_id": session_id})
    return False if existing else None
