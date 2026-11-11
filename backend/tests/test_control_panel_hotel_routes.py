from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from backend.api import control_panel_hotel_routes
from backend.main import app

client = TestClient(app)


def test_logged_user_hotels_forwards_bearer_token(monkeypatch):
    response = MagicMock()
    response.status_code = 200
    response.is_success = True
    response.json.return_value = [{"hotelID": 12, "hotelName": "Harbor Hotel"}]
    get = AsyncMock(return_value=response)

    class MockAsyncClient:
        def __init__(self, timeout):
            assert timeout == 10.0
            self.get = get

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

    monkeypatch.setattr(control_panel_hotel_routes, "PMS_API_BASE_URL", "https://pms.example")
    monkeypatch.setattr(control_panel_hotel_routes.httpx, "AsyncClient", MockAsyncClient)

    result = client.get(
        "/api/control-panel/hotels/logged-user",
        headers={"Authorization": "Bearer access.jwt.token"},
    )

    assert result.status_code == 200
    assert result.json() == [{"hotelID": 12, "hotelName": "Harbor Hotel"}]
    get.assert_awaited_once_with(
        "https://pms.example/api/hotel/logged-user-hotels",
        headers={
            "Accept": "application/json",
            "Authorization": "Bearer access.jwt.token",
        },
    )


def test_logged_user_hotels_requires_bearer_token():
    result = client.get("/api/control-panel/hotels/logged-user")

    assert result.status_code == 401
