from unittest.mock import AsyncMock, MagicMock

import httpx
from fastapi.testclient import TestClient

from backend.api import control_panel_auth_routes
from backend.main import app

client = TestClient(app)


def test_login_proxies_credentials_and_returns_tokens(monkeypatch):
    response = MagicMock()
    response.status_code = 200
    response.is_success = True
    response.json.return_value = {
        "accessToken": "access.jwt.token",
        "refreshToken": "refresh-token",
    }

    post = AsyncMock(return_value=response)

    class MockAsyncClient:
        def __init__(self, timeout):
            assert timeout == 10.0
            self.post = post

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

    monkeypatch.setattr(control_panel_auth_routes.httpx, "AsyncClient", MockAsyncClient)

    result = client.post(
        "/api/control-panel/auth/login",
        json={"userName": "frontdesk", "password": "secret"},
    )

    assert result.status_code == 200
    assert result.json() == {
        "accessToken": "access.jwt.token",
        "refreshToken": "refresh-token",
    }
    post.assert_awaited_once_with(
        f"{control_panel_auth_routes.HOTELMATE_PMS_URL}/api/auth/login",
        json={"userName": "frontdesk", "password": "secret"},
        headers={"Accept": "application/json"},
    )


def test_login_returns_generic_invalid_credentials_error(monkeypatch):
    response = MagicMock()
    response.status_code = 401
    response.is_success = False

    class MockAsyncClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def post(self, *args, **kwargs):
            return response

    monkeypatch.setattr(control_panel_auth_routes.httpx, "AsyncClient", MockAsyncClient)

    result = client.post(
        "/api/control-panel/auth/login",
        json={"userName": "frontdesk", "password": "wrong"},
    )

    assert result.status_code == 401
    assert result.json() == {"detail": "Invalid username or password."}


def test_login_reports_pms_connection_failure(monkeypatch):
    class MockAsyncClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def post(self, *args, **kwargs):
            request = httpx.Request("POST", "https://pms.example/api/auth/login")
            raise httpx.ConnectError("unavailable", request=request)

    monkeypatch.setattr(control_panel_auth_routes.httpx, "AsyncClient", MockAsyncClient)

    result = client.post(
        "/api/control-panel/auth/login",
        json={"userName": "frontdesk", "password": "secret"},
    )

    assert result.status_code == 502
    assert result.json() == {"detail": "Unable to connect to the HotelMate PMS."}
