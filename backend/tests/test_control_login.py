from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from pydantic import SecretStr

from backend.api import control


class _RateLimiter:
    def __init__(self, *args, **kwargs):
        pass

    async def allow(self, _key):
        return True, 4


class _ControlSession:
    def __init__(self, **_kwargs):
        pass

    async def insert(self):
        return None


class _PmsClient:
    def __init__(self, response):
        self.response = response
        self.request = None
        self.hotels_request = None
        self.hotels_response = httpx.Response(200, json=[])

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def post(self, url, *, json):
        self.request = (url, json)
        return self.response

    async def get(self, url, *, headers=None):
        self.hotels_request = (url, headers)
        return self.hotels_response


def _request():
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(database=object())))


@pytest.mark.parametrize(
    "service_url",
    ["https://api.hotelmate.app", "https://api.hotelmate.app/api"],
)
@pytest.mark.parametrize(
    "claims",
    [
        {"sub": "17", "role": "admin", "hotel_id": 42},
        {
            "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/nameidentifier": "17",
            "http://schemas.microsoft.com/ws/2008/06/identity/claims/role": "admin",
            "hotelId": 42,
        },
    ],
)
@pytest.mark.asyncio
async def test_login_uses_swagger_endpoint_and_contract_field_names(
    monkeypatch, service_url, claims
):
    pms_token = jwt.encode(
        claims,
        "pms-test-signing-key-that-is-long-enough",
        algorithm="HS256",
    )
    pms_client = _PmsClient(
        httpx.Response(200, json={"accessToken": pms_token, "refreshToken": "refresh"})
    )
    settings = SimpleNamespace(
        environment="production",
        pms_login_url=service_url,
        fernet_key=Fernet.generate_key().decode(),
        control_jwt_ttl_seconds=3600,
        control_jwt_secret=SecretStr("test-control-secret-with-at-least-32-bytes"),
    )
    monkeypatch.setattr(control, "get_settings", lambda: settings)
    monkeypatch.setattr(control, "RateLimitService", _RateLimiter)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_kwargs: pms_client)
    monkeypatch.setattr(control, "ControlSession", _ControlSession)

    await control.login(
        control.LoginRequest(username="frontdesk", password="secret"), _request()
    )

    assert pms_client.request == (
        "https://api.hotelmate.app/api/auth/login",
        {"userName": "frontdesk", "password": "secret"},
    )


@pytest.mark.asyncio
async def test_login_rejection_does_not_return_upstream_body(monkeypatch):
    pms_client = _PmsClient(
        httpx.Response(401, json={"message": "secret upstream diagnostics"})
    )
    settings = SimpleNamespace(
        environment="production",
        pms_login_url="https://pms.example/auth/login",
    )
    monkeypatch.setattr(control, "get_settings", lambda: settings)
    monkeypatch.setattr(control, "RateLimitService", _RateLimiter)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_kwargs: pms_client)

    with pytest.raises(HTTPException) as error:
        await control.login(
            control.LoginRequest(username="frontdesk", password="secret"), _request()
        )

    assert error.value.status_code == 401
    assert error.value.detail == "invalid PMS credentials"
    assert "secret upstream diagnostics" not in str(error.value.detail)


@pytest.mark.asyncio
async def test_login_rejects_access_token_without_identity_claims(monkeypatch):
    pms_token = jwt.encode(
        {"role": "admin", "hotel_id": 42},
        "pms-test-signing-key-that-is-long-enough",
        algorithm="HS256",
    )
    pms_client = _PmsClient(httpx.Response(200, json={"accessToken": pms_token}))
    settings = SimpleNamespace(
        environment="production",
        pms_login_url="https://pms.example/auth/login",
    )
    monkeypatch.setattr(control, "get_settings", lambda: settings)
    monkeypatch.setattr(control, "RateLimitService", _RateLimiter)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_kwargs: pms_client)

    with pytest.raises(HTTPException) as error:
        await control.login(
            control.LoginRequest(username="frontdesk", password="secret"), _request()
        )

    assert error.value.status_code == 502
    assert error.value.detail == "PMS access token is missing identity claims"


@pytest.mark.asyncio
async def test_login_rejects_non_json_success_response(monkeypatch):
    pms_client = _PmsClient(httpx.Response(200, text="not-json"))
    settings = SimpleNamespace(
        environment="production",
        pms_login_url="https://pms.example/auth/login",
    )
    monkeypatch.setattr(control, "get_settings", lambda: settings)
    monkeypatch.setattr(control, "RateLimitService", _RateLimiter)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_kwargs: pms_client)

    with pytest.raises(HTTPException) as error:
        await control.login(
            control.LoginRequest(username="frontdesk", password="secret"), _request()
        )

    assert error.value.status_code == 502
    assert error.value.detail == "invalid PMS login response"


@pytest.mark.parametrize(
    ("claims", "user_id", "role", "hotel_id"),
    [
        ({"uid": "u-1", "role": "Admin", "hotelId": "42"}, "u-1", "admin", 42),
        ({"UserId": "7", "role": "Owner", "HotelId": 5}, "7", "owner", 5),
        ({"userGUID": "g-1", "role": "SuperAdmin"}, "g-1", "superadmin", None),
        (
            {"unique_name": "frontdesk@hotel.example", "role": "Administrator", "hotel_id": 3},
            "frontdesk@hotel.example",
            "admin",
            3,
        ),
        (
            {"sub": "9", "role": ["IbeUser", "Admin"], "hotelId": 8},
            "9",
            "admin",
            8,
        ),
    ],
)
@pytest.mark.asyncio
async def test_login_accepts_common_pms_claim_spellings(
    monkeypatch, claims, user_id, role, hotel_id
):
    pms_token = jwt.encode(
        claims, "pms-test-signing-key-that-is-long-enough", algorithm="HS256"
    )
    pms_client = _PmsClient(httpx.Response(200, json={"accessToken": pms_token}))
    settings = SimpleNamespace(
        environment="production",
        pms_login_url="https://api.hotelmate.app",
        fernet_key=Fernet.generate_key().decode(),
        control_jwt_ttl_seconds=3600,
        control_jwt_secret=SecretStr("test-control-secret-with-at-least-32-bytes"),
    )
    saved = {}

    class _Session(_ControlSession):
        def __init__(self, **kwargs):
            saved.update(kwargs)

    monkeypatch.setattr(control, "get_settings", lambda: settings)
    monkeypatch.setattr(control, "RateLimitService", _RateLimiter)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_kwargs: pms_client)
    monkeypatch.setattr(control, "ControlSession", _Session)

    await control.login(
        control.LoginRequest(username="frontdesk", password="secret"), _request()
    )

    assert (saved["user_id"], saved["role"], saved["hotel_id"]) == (
        user_id,
        role,
        hotel_id,
    )


def _hotel_login_setup(monkeypatch, hotels_response):
    pms_token = jwt.encode(
        {"sub": "17", "role": "Admin"},
        "pms-test-signing-key-that-is-long-enough",
        algorithm="HS256",
    )
    pms_client = _PmsClient(httpx.Response(200, json={"accessToken": pms_token}))
    pms_client.hotels_response = hotels_response
    settings = SimpleNamespace(
        environment="production",
        pms_login_url="https://api.hotelmate.app",
        fernet_key=Fernet.generate_key().decode(),
        control_jwt_ttl_seconds=3600,
        control_jwt_secret=SecretStr("test-control-secret-with-at-least-32-bytes"),
    )
    saved = {}

    class _Session(_ControlSession):
        def __init__(self, **kwargs):
            saved.update(kwargs)

    monkeypatch.setattr(control, "get_settings", lambda: settings)
    monkeypatch.setattr(control, "RateLimitService", _RateLimiter)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_kwargs: pms_client)
    monkeypatch.setattr(control, "ControlSession", _Session)
    return pms_client, saved


@pytest.mark.asyncio
async def test_login_resolves_hotel_from_pms_when_token_has_no_hotel_claim(
    monkeypatch,
):
    client, saved = _hotel_login_setup(
        monkeypatch, httpx.Response(200, json=[{"hotelID": 42, "hotelName": "H"}])
    )
    await control.login(
        control.LoginRequest(username="frontdesk", password="secret"), _request()
    )
    assert saved["hotel_id"] == 42
    assert client.hotels_request[0] == (
        "https://api.hotelmate.app/api/hotel/logged-user-hotels"
    )
    assert client.hotels_request[1]["Authorization"].startswith("Bearer ")


@pytest.mark.asyncio
async def test_login_grants_all_accessible_hotels_without_choosing_one(monkeypatch):
    _, saved = _hotel_login_setup(
        monkeypatch,
        httpx.Response(200, json=[{"hotelID": 1, "hotelName": "A"}, {"hotelID": 2}]),
    )
    response = await control.login(
        control.LoginRequest(username="frontdesk", password="secret"), _request()
    )
    assert saved["hotel_ids"] == [1, 2]
    assert saved["hotel_id"] is None
    assert response.hotel_ids == [1, 2]
    assert response.role == "admin"


def test_hotel_access_is_role_based():
    admin = SimpleNamespace(role="admin", hotel_ids=[1, 2])
    superadmin = SimpleNamespace(role="superadmin", hotel_ids=[])
    assert control.can_access_hotel(admin, 2)
    assert not control.can_access_hotel(admin, 3)
    assert control.can_access_hotel(superadmin, 999)
    with pytest.raises(HTTPException) as error:
        control.require_hotel_access(admin, 3)
    assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_login_rejects_user_with_no_accessible_hotels(monkeypatch):
    _hotel_login_setup(monkeypatch, httpx.Response(200, json=[]))
    with pytest.raises(HTTPException) as error:
        await control.login(
            control.LoginRequest(username="frontdesk", password="secret"), _request()
        )
    assert error.value.status_code == 403
    assert error.value.detail == "hotel scope is required"