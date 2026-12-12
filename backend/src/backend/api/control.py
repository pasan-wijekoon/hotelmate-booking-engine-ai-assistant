from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import jwt
from cryptography.fernet import Fernet
from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel, Field

from backend.core.config import get_settings
from backend.core.context import normalize_hotel_id
from backend.data.models import ControlSession
from backend.data.rate_limit import RateLimitService

router = APIRouter(prefix="/control", tags=["control"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=1, max_length=512)


class LoginResponse(BaseModel):
    access_token: str
    expires_at: datetime


def _fernet(settings) -> Fernet:
    key = settings.fernet_key
    if not key:
        if settings.environment == "production":
            raise RuntimeError("HOTELMATE_FERNET_KEY is required in production")
        key = Fernet.generate_key().decode()
    return Fernet(key.encode() if isinstance(key, str) else key)


@router.post("/auth/login", response_model=LoginResponse)
async def login(payload: LoginRequest, request: Request) -> LoginResponse:
    settings = get_settings()
    database = request.app.state.database
    limiter = RateLimitService(database, capacity=5, refill_per_second=5 / 60)
    allowed, remaining = await limiter.allow(f"login:{payload.username.lower()}")
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="too many login attempts",
            headers={"X-RateLimit-Remaining": str(remaining)},
        )
    if settings.environment == "development" and not settings.pms_login_url:
        user_id = payload.username
        role = "admin"
        hotel_id = 1
        pms_token = "development-pms-token"
    else:
        if not settings.pms_login_url:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="PMS login is not configured",
            )
        import httpx

        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.post(
                settings.pms_login_url, json=payload.model_dump()
            )
        if response.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="invalid PMS credentials",
            )
        body = response.json()
        pms_token = body["accessToken"]
        user_id = str(body["userId"])
        claim_role = str(body["role"]).lower()
        role = {
            "owner": "owner",
            "administrator": "admin",
            "admin": "admin",
            "superadmin": "superadmin",
        }.get(claim_role)
        if role is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="unknown PMS role"
            )
        raw_hotel_id = body.get("hotelId")
        hotel_id = (
            normalize_hotel_id(raw_hotel_id)
            if role != "superadmin" and raw_hotel_id is not None
            else None
        )
        if role != "superadmin" and hotel_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="hotel scope is required"
            )

    expires_at = datetime.now(tz=UTC) + timedelta(
        seconds=settings.control_jwt_ttl_seconds
    )
    session_id = uuid4().hex
    token = jwt.encode(
        {
            "sub": user_id,
            "role": role,
            "hotel_id": hotel_id,
            "sid": session_id,
            "iss": "hotelmate-control",
            "aud": "hotelmate-control-panel",
            "exp": expires_at,
        },
        settings.control_jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    record = ControlSession(
        token_digest=sha256(token.encode()).hexdigest(),
        session_id=session_id,
        pms_token_encrypted=_fernet(settings).encrypt(pms_token.encode()).decode(),
        user_id=user_id,
        role=role,
        hotel_id=hotel_id,
        expires_at=expires_at,
    )
    await record.insert()
    return LoginResponse(access_token=token, expires_at=expires_at)


@router.get("/auth/me")
async def me(authorization: str = Header(...)) -> dict:
    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid control token"
        )
    settings = get_settings()
    token = authorization.removeprefix("Bearer ")
    try:
        claims = jwt.decode(
            token,
            settings.control_jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            issuer="hotelmate-control",
            audience="hotelmate-control-panel",
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid control token"
        ) from exc
    digest = sha256(token.encode()).hexdigest()
    record = await ControlSession.find_one(
        {"token_digest": digest, "session_id": claims["sid"]}
    )
    if record is None or record.expires_at <= datetime.now(tz=UTC):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="control session is expired or revoked",
        )
    return {"user_id": record.user_id, "role": record.role, "hotel_id": record.hotel_id}
