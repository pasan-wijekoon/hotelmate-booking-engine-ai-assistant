"""
Guest Chat Streaming & SSE Routes.
Provides:
- POST /api/chat/stream: Streams SSE events (status, reply, ui, done, error) from isolated coordinator process.

Guest contact details can be collected through the direct form endpoint and are
persisted directly to agent_states in MongoDB, never sent through the LLM prompt.
"""

from typing import AsyncGenerator
import asyncio
import time
import json
import logging
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.agents.default.coordinator.session_manager import (
    default_session_manager,
    SessionCapacityError,
    WorkerStartupError,
)
from backend.database.database import db_manager
from backend.models.documents import ChatSessionDocument, document_dict
from backend.models.chat_session import ChatMessage, MessageRole
from backend.timing import timed
from backend.config import MAX_CHAT_HISTORY_MESSAGES, RUN_TIMEOUT_SECONDS
from backend.service.chat_session_service import append_message_to_session

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["Guest Chat"])
_cleanup_tasks: set = set()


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
        yield f"event: status\ndata: {json.dumps({'label': 'typing'})}\n\n"
        # Lock per session so turns are serialized
        async with active_proc.lock:
            completed = False
            cleanup_needed = False
            run_id = uuid.uuid4().hex
            reply_chunk_seen = False
            # 1. Append user message to database
            db = db_manager.db
            if db is not None:
                await append_message_to_session(
                    db,
                    payload.hotel_id,
                    payload.session_id,
                    "guest",
                    payload.message,
                )

            # 2. Retrieve history for coordinator
            history = []
            with timed("chat_stream.history_fetch"):
                if db is not None:
                    session_doc = await ChatSessionDocument.find_one({"session_id": payload.session_id, "hotel_id": payload.hotel_id})
                    session_data = document_dict(session_doc) if session_doc else None
                    if session_data and "messages" in session_data:
                        for m in session_data["messages"]:
                            role = "user" if m.get("role") == MessageRole.GUEST.value else "assistant"
                            history.append({"role": role, "content": m.get("content", "")})
                    history = history[-MAX_CHAT_HISTORY_MESSAGES:]
            if not history:
                history = [{"role": "user", "content": payload.message}]

            # 3. Instruct worker process to execute
            await active_proc.send_command({
                "type": "run",
                "run_id": run_id,
                "messages": history,
            })

            full_reply_text = ""
            deadline = time.monotonic() + RUN_TIMEOUT_SECONDS + 15
            try:
                try:
                    event_stream = active_proc.read_events(run_id)
                except TypeError:
                    event_stream = active_proc.read_events()
                async for event in event_stream:
                    # Handle client disconnect
                    if await request.is_disconnected():
                        logger.info("Client disconnected during SSE stream for %s", payload.session_id)
                        cleanup_needed = True
                        break

                    ev_type = event.get("type")
                    if ev_type == "status":
                        yield f"event: status\ndata: {json.dumps({'label': event.get('label')})}\n\n"
                    elif ev_type == "reply":
                        reply_chunk_seen = True
                        yield f"event: reply\ndata: {json.dumps({'text': event.get('text', '')})}\n\n"
                    elif ev_type == "ui":
                        yield f"event: ui\ndata: {json.dumps(event.get('payload', {}))}\n\n"
                    elif ev_type == "final":
                        text = event.get("text", "")
                        full_reply_text = text
                        if not reply_chunk_seen:
                            chunk_size = 20
                            for i in range(0, len(text), chunk_size):
                                yield f"event: reply\ndata: {json.dumps({'text': text[i:i+chunk_size]})}\n\n"
                    elif ev_type == "done":
                        completed = True
                        yield f"event: done\ndata: {json.dumps({'status': 'complete'})}\n\n"
                        break
                    elif ev_type == "error":
                        completed = True
                        if event.get("code") in ("worker_exited", "llm_timeout"):
                            cleanup_needed = True
                        yield f"event: error\ndata: {json.dumps({'code': event.get('code'), 'message': event.get('message')})}\n\n"
                        break
                    elif ev_type == "tick":
                        if time.monotonic() >= deadline:
                            completed = True
                            cleanup_needed = True
                            yield f"event: error\ndata: {json.dumps({'code': 'llm_timeout', 'message': 'The assistant took too long to respond.'})}\n\n"
                            break
                        yield ": keepalive\n\n"
            except Exception as exc:
                cleanup_needed = True
                yield f"event: error\ndata: {json.dumps({'code': 'stream_error', 'message': str(exc)})}\n\n"

            # 4. Save final assistant response to DB
            if full_reply_text and db is not None:
                await append_message_to_session(
                    db,
                    payload.hotel_id,
                    payload.session_id,
                    "assistant",
                    full_reply_text,
                )
            if not completed or cleanup_needed:
                task = asyncio.create_task(default_session_manager.stop_session(payload.session_id))
                _cleanup_tasks.add(task)
                task.add_done_callback(_cleanup_tasks.discard)

    return StreamingResponse(
        sse_event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


