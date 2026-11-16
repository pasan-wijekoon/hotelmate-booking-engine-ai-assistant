import pytest
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend.api import chat_routes
from backend.db.database import db_manager
from backend.main import app
from backend.service.openrouter_chat_service import (
    OpenRouterConfigurationError,
    OpenRouterProviderError,
)

client = TestClient(app)


def test_generate_chat_reply(mock_coordinator):
    mock_coordinator.return_value = "Welcome to our hotel."
    response = client.post(
        "/api/chat/generate",
        json={
            "hotel_id": 1,
            "session_id": "session-1",
            "messages": [
                {"role": "user", "content": "Hello"},
            ],
        },
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "Welcome to our hotel."}
    mock_coordinator.assert_awaited_once_with(
        db_manager.db,
        1,
        "session-1",
        [{"role": "user", "content": "Hello"}],
    )


def test_generate_chat_reply_requires_last_turn_from_guest(mock_coordinator):
    response = client.post(
        "/api/chat/generate",
        json={
            "hotel_id": 1,
            "session_id": "session-1",
            "messages": [{"role": "model", "content": "Hello"}],
        },
    )

    assert response.status_code == 422
    mock_coordinator.assert_not_awaited()


def test_generate_chat_reply_reports_missing_openrouter_configuration(mock_coordinator):
    mock_coordinator.side_effect = OpenRouterConfigurationError(
        "OpenRouter is not configured."
    )
    response = client.post(
        "/api/chat/generate",
        json={
            "hotel_id": 1,
            "session_id": "session-1",
            "messages": [{"role": "user", "content": "Hello"}],
        },
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "OpenRouter is not configured."


def test_generate_chat_reply_reports_provider_failure(mock_coordinator):
    mock_coordinator.side_effect = OpenRouterProviderError(
        "OpenRouter could not generate a response."
    )
    response = client.post(
        "/api/chat/generate",
        json={
            "hotel_id": 1,
            "session_id": "session-1",
            "messages": [{"role": "user", "content": "Hello"}],
        },
    )

    assert response.status_code == 502
    assert response.json()["detail"] == "OpenRouter could not generate a response."


@pytest.fixture
def mock_coordinator(monkeypatch):
    mock = AsyncMock(return_value="Test response")
    monkeypatch.setattr(db_manager, "db", object())
    monkeypatch.setattr(chat_routes, "coordinator_reply", mock)
    return mock
