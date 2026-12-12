import logging
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import jwt
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from backend.core.config import get_settings
from backend.core.context import normalize_hotel_id, platform_context
from backend.data.models import ControlSession
from backend.data.rate_limit import RateLimitService
from backend.gateway import (
    GatewayError,
    GatewayRequest,
    GatewayResponse,
    OutboundGateway,
    Scope,
)

router = APIRouter(prefix="/control", tags=["control"])
logger = logging.getLogger(__name__)

# Declares a bearer security scheme in OpenAPI so Swagger UI (/docs) shows the
# "Authorize" button and sends the pasted token on every protected route.
control_bearer = HTTPBearer(
    scheme_name="ControlBearer",
    bearerFormat="JWT",
    description="Control-panel access token returned by POST /control/auth/login",
    auto_error=False,
)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=1, max_length=512)


class LoginResponse(BaseModel):
    access_token: str
    expires_at: datetime
    role: str | None = None
    # Every hotel this user may access. Empty for superadmin (all hotels).
    hotel_ids: list[int] = Field(default_factory=list)


def _fernet(settings) -> Fernet:
    key = settings.fernet_key
    if not key:
        if settings.environment == "production":
            raise RuntimeError("HOTELMATE_FERNET_KEY is required in production")
        key = Fernet.generate_key().decode()
    return Fernet(key.encode() if isinstance(key, str) else key)


def _pms_login_endpoint(service_url: str) -> str:
    base_url = service_url.rstrip("/")
    if base_url.endswith(("/api/auth/login", "/auth/login")):
        return base_url
    if base_url.endswith("/api"):
        return f"{base_url}/auth/login"
    return f"{base_url}/api/auth/login"


_NAMEID_URI = "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/nameidentifier"
_ROLE_URI = "http://schemas.microsoft.com/ws/2008/06/identity/claims/role"

# ASP.NET / JWT libraries emit different claim names depending on configuration
# (short "nameid"/"role" names, long schema URIs, or custom names such as "uid"
# and "userGUID"), so each lookup accepts every known spelling.
_USER_ID_CLAIMS = (
    "sub",
    "nameid",
    "nameidentifier",
    _NAMEID_URI,
    "uid",
    "id",
    "userId",
    "user_id",
    "userGuid",
    "userGUID",
    "user_guid",
    "oid",
)
# Used only when the token carries no stable user id at all.
_USER_FALLBACK_CLAIMS = (
    "unique_name",
    "preferred_username",
    "userName",
    "username",
    "email",
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name",
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress",
    "name",
)
_ROLE_CLAIMS = ("role", "roles", _ROLE_URI)
_HOTEL_CLAIMS = ("hotel_id", "hotelId", "hotelID", "HotelId", "hotel")

_ROLE_MAP = {
    "owner": "owner",
    "administrator": "admin",
    "admin": "admin",
    "superadmin": "superadmin",
    "super_admin": "superadmin",
    "super admin": "superadmin",
}
# When a token carries several roles, the most privileged recognised one wins.
_ROLE_PRIORITY = ("superadmin", "owner", "admin")


def _claim_value(claims: Mapping[str, object], *names: str) -> object | None:
    """Return the first non-empty claim, matching names case-insensitively."""
    lowered = {str(key).lower(): value for key, value in claims.items()}
    for name in names:
        for value in (claims.get(name), lowered.get(name.lower())):
            if isinstance(value, (list, tuple)):
                value = next(
                    (item for item in value if item is not None and item != ""), None
                )
            if value is not None and value != "":
                return value
    return None


def _valid_identity(value: object | None) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    text = str(value).strip()
    return text or None


def _claim_values(claims: Mapping[str, object], *names: str) -> list[str]:
    """Return every value for the named claims (a claim may be a list)."""
    lowered = {str(key).lower(): value for key, value in claims.items()}
    values: list[str] = []
    for name in names:
        raw = claims.get(name, lowered.get(name.lower()))
        items = raw if isinstance(raw, (list, tuple)) else [raw]
        values.extend(str(i).strip() for i in items if i is not None and i != "")
    return values


def _hotel_ids_from_claims(claims: Mapping[str, object]) -> list[int]:
    """Normalize every hotel identifier in the PMS token, preserving order."""
    hotel_ids: list[int] = []
    for raw in _claim_values(claims, *_HOTEL_CLAIMS):
        try:
            hotel_id = normalize_hotel_id(raw)
        except (TypeError, ValueError):
            continue
        if hotel_id not in hotel_ids:
            hotel_ids.append(hotel_id)
    return hotel_ids


def _map_role(claims: Mapping[str, object]) -> str | None:
    mapped = {
        _ROLE_MAP[value.lower()]
        for value in _claim_values(claims, *_ROLE_CLAIMS)
        if value.lower() in _ROLE_MAP
    }
    return next((role for role in _ROLE_PRIORITY if role in mapped), None)


def _pms_hotels_endpoint(service_url: str) -> str:
    login_endpoint = _pms_login_endpoint(service_url)
    return f"{login_endpoint.removesuffix('/auth/login')}/hotel/logged-user-hotels"


async def _call_pms(
    gateway: OutboundGateway, request: GatewayRequest, failure: str
) -> GatewayResponse:
    """Control-panel PMS calls have no chat session, so use platform scope."""
    try:
        with platform_context("control-auth"):
            return await gateway.send(request)
    except GatewayError as exc:
        logger.warning("PMS call failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=failure
        ) from exc


async def _fetch_accessible_hotels(
    gateway: OutboundGateway, service_url: str, pms_token: str
) -> dict[int, str | None]:
    """Return every hotel the PMS user can access, as {hotel_id: name}.

    The PMS access token does not include hotels; they come from
    GET /api/hotel/logged-user-hotels (HotelMasterDto.hotelID).
    """
    response = await _call_pms(
        gateway,
        GatewayRequest(
            "GET",
            _pms_hotels_endpoint(service_url),
            headers={"Authorization": f"Bearer {pms_token}"},
            scope=Scope.PLATFORM,
        ),
        "unable to load PMS hotels",
    )
    if response.status_code in (401, 403):
        return {}
    if response.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="unable to load PMS hotels",
        )
    try:
        body = response.json()
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="invalid PMS hotels response",
        ) from exc
    hotels: dict[int, str | None] = {}
    for item in body if isinstance(body, list) else []:
        if not isinstance(item, Mapping):
            continue
        try:
            raw = _claim_value(item, "hotelID", "hotelId", "hotel_id", "id")
            if raw is None:
                continue
            name = _claim_value(item, "hotelName", "name")
            hotels.setdefault(
                normalize_hotel_id(raw), name if isinstance(name, str) else None
            )
        except (TypeError, ValueError):
            continue
    return hotels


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
    user_id: str
    role: str | None
    hotel_id: int | None
    hotel_ids: list[int]
    pms_token: str
    if settings.environment == "development" and not settings.pms_login_url:
        user_id = payload.username
        role = "admin"
        hotel_id = 1
        hotel_ids = [1]
        pms_token = "development-pms-token"
    else:
        if not settings.pms_login_url:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="PMS login is not configured",
            )
        gateway: OutboundGateway = request.app.state.gateway
        response = await _call_pms(
            gateway,
            GatewayRequest(
                "POST",
                _pms_login_endpoint(settings.pms_login_url),
                json={"userName": payload.username, "password": payload.password},
                scope=Scope.PLATFORM,
            ),
            "unable to reach PMS login",
        )
        if response.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="invalid PMS credentials",
            )
        try:
            body = response.json()
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="invalid PMS login response",
            ) from exc
        if (
            not isinstance(body, dict)
            or not isinstance(body.get("accessToken"), str)
            or not body["accessToken"]
        ):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="invalid PMS login response",
            )
        pms_token = body["accessToken"]
        try:
            claims = jwt.decode(
                pms_token,
                options={"verify_signature": False, "verify_exp": False},
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="invalid PMS access token",
            ) from exc
        found_user_id = _valid_identity(_claim_value(claims, *_USER_ID_CLAIMS))
        if found_user_id is None:
            found_user_id = _valid_identity(
                _claim_value(claims, *_USER_FALLBACK_CLAIMS)
            )
        if found_user_id is None:
            # Log claim *names* only (never values) so a mismatch between the PMS
            # token and the accepted claim names can be diagnosed from the logs.
            logger.warning(
                "PMS access token has no usable identity claim; claim names: %s",
                sorted(str(key) for key in claims),
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="PMS access token is missing identity claims",
            )
        user_id = found_user_id
        role = _map_role(claims)
        if role is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="unknown PMS role"
            )
        hotel_ids = []
        hotel_id = None
        if role != "superadmin":
            # Access is role based: owners/admins may use every hotel the PMS
            # says they can access, not just one.
            hotel_ids = _hotel_ids_from_claims(claims)
            if not hotel_ids:
                hotel_ids = list(
                    await _fetch_accessible_hotels(
                        gateway, settings.pms_login_url, pms_token
                    )
                )
            if not hotel_ids:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="hotel scope is required",
                )
            if len(hotel_ids) == 1:
                hotel_id = hotel_ids[0]

    expires_at = datetime.now(tz=UTC) + timedelta(
        seconds=settings.control_jwt_ttl_seconds
    )
    session_id = uuid4().hex
    token = jwt.encode(
        {
            "sub": user_id,
            "role": role,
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
        hotel_ids=hotel_ids,
        expires_at=expires_at,
    )
    await record.insert()
    return LoginResponse(
        access_token=token,
        expires_at=expires_at,
        role=role,
        hotel_ids=hotel_ids,
    )


async def get_control_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(control_bearer),
) -> ControlSession:
    """Verify the control JWT and its persisted session.

    Add `Depends(get_control_principal)` to any route that needs a signed-in
    control-panel user; Swagger UI then shows the lock icon on that route.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid control token"
        )
    settings = get_settings()
    token = credentials.credentials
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
    return record


def can_access_hotel(principal: ControlSession, hotel_id: int) -> bool:
    """Role based hotel access: superadmin sees all, others only their hotels."""
    if principal.role == "superadmin":
        return True
    # The legacy single-hotel field keeps sessions issued before hotel_ids
    # existed scoped correctly while they remain valid.
    hotel_ids = getattr(principal, "hotel_ids", None) or []
    legacy_hotel_id = getattr(principal, "hotel_id", None)
    return hotel_id in hotel_ids or hotel_id == legacy_hotel_id


def require_hotel_access(principal: ControlSession, hotel_id: int) -> None:
    if not can_access_hotel(principal, hotel_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="hotel access denied"
        )


@router.get("/auth/me")
async def me(record: ControlSession = Depends(get_control_principal)) -> dict:
    return {
        "user_id": record.user_id,
        "role": record.role,
        "hotel_ids": record.hotel_ids,
        "all_hotels": record.role == "superadmin",
    }
