from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.main import app
from backend.service import pms_hotel_service

client = TestClient(app)


@pytest.mark.asyncio
async def test_fetch_logged_user_hotels_forwards_bearer_token(monkeypatch):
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

    monkeypatch.setattr(pms_hotel_service, "PMS_API_BASE_URL", "https://pms.example")
    monkeypatch.setattr(pms_hotel_service.httpx, "AsyncClient", MockAsyncClient)

    result = await pms_hotel_service.fetch_logged_user_hotels("Bearer access.jwt.token")

    assert result == [{"hotelID": 12, "hotelName": "Harbor Hotel"}]
    get.assert_awaited_once_with(
        "https://pms.example/api/hotel/logged-user-hotels",
        headers={
            "Accept": "application/json",
            "Authorization": "Bearer access.jwt.token",
        },
    )


@pytest.mark.asyncio
async def test_fetch_logged_user_hotels_requires_bearer_token():
    with pytest.raises(HTTPException) as exception:
        await pms_hotel_service.fetch_logged_user_hotels(None)

    assert exception.value.status_code == 401


def test_logged_user_hotels_backend_route_is_removed():
    result = client.get("/api/control-panel/hotels/logged-user")

    assert result.status_code == 404
