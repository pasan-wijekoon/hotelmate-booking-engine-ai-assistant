import pytest
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend.api import chat_routes
from backend.main import app
from backend.service.openrouter_chat_service import (
    OpenRouterConfigurationError,
    OpenRouterProviderError,
)

client = TestClient(app)


def test_generate_chat_reply(mock_openrouter):
    mock_openrouter.return_value = "Welcome to our hotel."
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
    mock_openrouter.assert_awaited_once_with(
        [{"role": "user", "content": "Hello"}],
    )


def test_generate_chat_reply_requires_last_turn_from_guest(mock_openrouter):
    response = client.post(
        "/api/chat/generate",
        json={
            "hotel_id": 1,
            "session_id": "session-1",
            "messages": [{"role": "model", "content": "Hello"}],
        },
    )

    assert response.status_code == 422
    mock_openrouter.assert_not_awaited()


def test_generate_chat_reply_reports_missing_openrouter_configuration(mock_openrouter):
    mock_openrouter.side_effect = OpenRouterConfigurationError(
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


def test_generate_chat_reply_reports_provider_failure(mock_openrouter):
    mock_openrouter.side_effect = OpenRouterProviderError(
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
def mock_openrouter(monkeypatch):
    mock = AsyncMock(return_value="Test response")
    monkeypatch.setattr(chat_routes, "generate_openrouter_reply", mock)
    return mock
