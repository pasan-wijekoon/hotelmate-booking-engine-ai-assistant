"""
Guest Chat Streaming & SSE Routes.
Provides:
- POST /api/chat/stream: Streams SSE events (status, reply, ui, done, error) from isolated coordinator process.

Guest contact details can be collected through the direct form endpoint and are
persisted directly to agent_states in MongoDB, never sent through the LLM prompt.
"""

from typing import AsyncGenerator
import json
import logging
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.coordinator.session_manager import (
    default_session_manager,
    SessionCapacityError,
    WorkerStartupError,
)
from backend.db.database import db_manager
from backend.models.chat_session import ChatMessage, MessageRole
from backend.timing import timed

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["Guest Chat"])


class StreamChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=128)
    hotel_id: int = Field(default=1, gt=0)
    message: str = Field(..., min_length=1, max_length=4000)
    language_hint: str | None = None


@router.post("/stream")
async def chat_stream_endpoint(payload: StreamChatRequest, request: Request) -> StreamingResponse:
    """
    Streams server-sent events for a guest turn.
    Spawns or reuses a dedicated process for the session.
    """
    try:
        with timed("session_manager.get_or_start"):
            active_proc = await default_session_manager.get_or_start(
                hotel_id=payload.hotel_id,
                session_id=payload.session_id,
                language=payload.language_hint,
            )
    except SessionCapacityError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (NotImplementedError, OSError, WorkerStartupError) as exc:
        logger.exception("Unable to start chat worker for session %s", payload.session_id)
        raise HTTPException(
            status_code=503,
            detail="Chat worker is temporarily unavailable. Please try again.",
        ) from exc

    async def sse_event_generator() -> AsyncGenerator[str, None]:
        # Lock per session so turns are serialized
        async with active_proc.lock:
            # 1. Append user message to database
            db = db_manager.db
            if db is not None:
                user_msg = ChatMessage(
                    role=MessageRole.GUEST,
                    content=payload.message,
                    created_at=datetime.now(timezone.utc),
                )
                await db["chat_sessions"].update_one(
                    {"session_id": payload.session_id, "hotel_id": payload.hotel_id},
                    {
                        "$push": {"messages": user_msg.model_dump()},
                        "$set": {"last_active_at": datetime.now(timezone.utc)},
                    },
                    upsert=True,
                )

            # 2. Retrieve history for coordinator
            history = []
            with timed("chat_stream.history_fetch"):
                if db is not None:
                    session_doc = await db["chat_sessions"].find_one({"session_id": payload.session_id})
                    if session_doc and "messages" in session_doc:
                        for m in session_doc["messages"]:
                            role = "user" if m.get("role") == MessageRole.GUEST.value else "assistant"
                            history.append({"role": role, "content": m.get("content", "")})
            if not history:
                history = [{"role": "user", "content": payload.message}]

            # 3. Instruct worker process to execute
            await active_proc.send_command({
                "type": "run",
                "run_id": f"run_{int(datetime.now().timestamp())}",
                "messages": history,
            })

            full_reply_text = ""
            try:
                async for event in active_proc.read_events():
                    # Handle client disconnect
                    if await request.is_disconnected():
                        logger.info("Client disconnected during SSE stream for %s", payload.session_id)
                        break

                    ev_type = event.get("type")
                    if ev_type == "status":
                        yield f"event: status\ndata: {json.dumps({'label': event.get('label')})}\n\n"
                    elif ev_type == "ui":
                        yield f"event: ui\ndata: {json.dumps(event.get('payload', {}))}\n\n"
                    elif ev_type == "final":
                        text = event.get("text", "")
                        full_reply_text = text
                        # Stream checked reply in small readable chunks
                        chunk_size = 20
                        for i in range(0, len(text), chunk_size):
                            yield f"event: reply\ndata: {json.dumps({'text': text[i:i+chunk_size]})}\n\n"
                    elif ev_type == "done":
                        yield f"event: done\ndata: {json.dumps({'status': 'complete'})}\n\n"
                        break
                    elif ev_type == "error":
                        yield f"event: error\ndata: {json.dumps({'code': event.get('code'), 'message': event.get('message')})}\n\n"
                        break
            except Exception as exc:
                yield f"event: error\ndata: {json.dumps({'code': 'stream_error', 'message': str(exc)})}\n\n"

            # 4. Save final assistant response to DB
            if full_reply_text and db is not None:
                assistant_msg = ChatMessage(
                    role=MessageRole.ASSISTANT,
                    content=full_reply_text,
                    created_at=datetime.now(timezone.utc),
                )
                await db["chat_sessions"].update_one(
                    {"session_id": payload.session_id, "hotel_id": payload.hotel_id},
                    {
                        "$push": {"messages": assistant_msg.model_dump()},
                        "$set": {"last_active_at": datetime.now(timezone.utc)},
                    },
                )

    return StreamingResponse(
        sse_event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


