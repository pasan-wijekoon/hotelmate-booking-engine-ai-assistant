from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from starlette.responses import StreamingResponse

from backend.core.config import get_settings
from backend.core.context import (
    get_session_context,
    normalize_hotel_id,
    session_context,
)
from backend.core.logging import mask_card_numbers
from backend.data.models import Hotel, Outbox, Session
from backend.data.rate_limit import RateLimitService
from backend.data.repository import ScopedRepository

router = APIRouter(prefix="/widget", tags=["widget"])


class CreateSessionRequest(BaseModel):
    hotel_guid: str = Field(min_length=1, max_length=128)
    origin: str | None = None


class CreateSessionResponse(BaseModel):
    session_id: str
    session_token: str


class MessageRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    message_id: str = Field(min_length=1, max_length=128)
    content: str = Field(min_length=1, max_length=20_000)


def mask_cards(text: str) -> str:
    return mask_card_numbers(text)


@router.post("/session", response_model=CreateSessionResponse)
async def create_session(
    payload: CreateSessionRequest, request: Request
) -> CreateSessionResponse:
    settings = get_settings()
    if payload.origin:
        origin = payload.origin.lower().rstrip("/")
        allowed = {item.lower().rstrip("/") for item in settings.cors_origins}
        if origin not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="origin is not allowed"
            )

    hotel = await Hotel.find_one({"hotel_guid": payload.hotel_guid})
    if hotel is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="hotel not found"
        )
    hotel_id = normalize_hotel_id(hotel.hotel_id)
    session_id = uuid4().hex
    retention_until = datetime.now(tz=UTC) + timedelta(days=30)
    session = Session(
        hotel_id=hotel_id,
        hotel_guid=payload.hotel_guid,
        _id=session_id,
        notice_version="v1",
        retention_until=retention_until,
    )
    await session.insert()

    token = jwt.encode(
        {
            "sid": session_id,
            "hotel_id": hotel_id,
            "exp": datetime.now(tz=UTC) + timedelta(minutes=30),
        },
        settings.control_jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    return CreateSessionResponse(session_id=session_id, session_token=token)


@router.post("/messages", status_code=202)
async def send_message(
    payload: MessageRequest,
    request: Request,
    authorization: str = Header(...),
):
    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session token"
        )
    settings = get_settings()
    try:
        claims = jwt.decode(
            authorization.removeprefix("Bearer "),
            settings.control_jwt_secret.get_secret_value(),
            algorithms=["HS256"],
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session token"
        ) from exc
    if claims.get("sid") != payload.session_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="session mismatch"
        )

    hotel_id = normalize_hotel_id(claims["hotel_id"])
    limiter = RateLimitService(
        request.app.state.database,
        capacity=30,
        refill_per_second=0.5,
    )
    allowed, remaining = await limiter.allow(f"chat:{payload.session_id}")
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="chat rate limit exceeded",
            headers={"X-RateLimit-Remaining": str(remaining)},
        )
    with session_context(hotel_id=hotel_id, session_id=payload.session_id):
        session = await Session.find_one(
            {"_id": payload.session_id, "hotel_id": hotel_id}
        )
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="session not found"
            )
        repository = ScopedRepository(get_session_context())
        masked = mask_cards(payload.content)
        _inbox, created = await repository.insert_inbox(
            payload.session_id,
            payload.message_id,
            {"content": masked, "content_type": "text"},
        )
        if not created:
            return {
                "status": "accepted",
                "message_id": payload.message_id,
                "idempotent": True,
            }
        session.message_seq += 1
        session.last_active_at = datetime.now(tz=UTC)
        await session.save_changes()
        await repository.append_outbox(session, "status", {"text": "accepted"})
        return {
            "status": "accepted",
            "message_id": payload.message_id,
            "idempotent": False,
        }


@router.get("/stream")
async def stream(
    session_id: str,
    authorization: str = Header(...),
    last_event_id: str = Header("0", alias="Last-Event-ID"),
):
    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session token"
        )
    settings = get_settings()
    try:
        claims = jwt.decode(
            authorization.removeprefix("Bearer "),
            settings.control_jwt_secret.get_secret_value(),
            algorithms=["HS256"],
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session token"
        ) from exc
    if claims.get("sid") != session_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="session mismatch"
        )
    hotel_id = normalize_hotel_id(claims["hotel_id"])

    async def event_stream():
        last_seq = int(last_event_id)
        while True:
            events = (
                await Outbox.find(
                    {
                        "hotel_id": hotel_id,
                        "session_id": session_id,
                        "seq": {"$gt": last_seq},
                    }
                )
                .sort("seq")
                .to_list()
            )
            for event in events:
                last_seq = event.seq
                yield f"id: {event.seq}\nevent: {event.type}\ndata: {event.payload}\n\n"
            yield ": heartbeat\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
