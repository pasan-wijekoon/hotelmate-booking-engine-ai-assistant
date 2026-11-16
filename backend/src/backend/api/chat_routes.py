from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.service.openrouter_chat_service import (
    OpenRouterConfigurationError,
    OpenRouterProviderError,
)
from backend.db.database import db_manager
from backend.service.session_coordinator import coordinator_reply

router = APIRouter(prefix="/api/chat", tags=["Guest Chat"])


class ChatTurn(BaseModel):
    role: Literal["user", "model"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    hotel_id: int = Field(gt=0)
    session_id: str = Field(min_length=1, max_length=128)
    messages: list[ChatTurn] = Field(min_length=1, max_length=20)


class ChatResponse(BaseModel):
    reply: str


@router.post("/generate", response_model=ChatResponse)
async def generate_chat_reply(payload: ChatRequest) -> ChatResponse:
    if payload.messages[-1].role != "user":
        raise HTTPException(status_code=422, detail="The last chat message must be from the guest.")

    try:
        if db_manager.db is None:
            raise HTTPException(status_code=503, detail="Database is unavailable.")
        reply = await coordinator_reply(db_manager.db, payload.hotel_id, payload.session_id,
            [message.model_dump() for message in payload.messages])
    except OpenRouterConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OpenRouterProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return ChatResponse(reply=reply)
