import pytest
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend.api import chat_routes
from backend.main import app
from backend.service.gemini_chat_service import (
    GeminiConfigurationError,
    GeminiProviderError,
)

client = TestClient(app)


def test_generate_chat_reply(mock_gemini):
    mock_gemini.return_value = "Welcome to our hotel."
    response = client.post(
        "/api/chat/generate",
        json={
            "hotel_id": 1,
            "messages": [
                {"role": "user", "content": "Hello"},
            ],
        },
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "Welcome to our hotel."}
    mock_gemini.assert_awaited_once_with([{"role": "user", "content": "Hello"}])


def test_generate_chat_reply_requires_last_turn_from_guest(mock_gemini):
    response = client.post(
        "/api/chat/generate",
        json={
            "hotel_id": 1,
            "messages": [{"role": "model", "content": "Hello"}],
        },
    )

    assert response.status_code == 422
    mock_gemini.assert_not_awaited()


def test_generate_chat_reply_reports_missing_gemini_configuration(mock_gemini):
    mock_gemini.side_effect = GeminiConfigurationError("Gemini is not configured.")
    response = client.post(
        "/api/chat/generate",
        json={"hotel_id": 1, "messages": [{"role": "user", "content": "Hello"}]},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Gemini is not configured."


def test_generate_chat_reply_reports_provider_failure(mock_gemini):
    mock_gemini.side_effect = GeminiProviderError("Gemini could not generate a response.")
    response = client.post(
        "/api/chat/generate",
        json={"hotel_id": 1, "messages": [{"role": "user", "content": "Hello"}]},
    )

    assert response.status_code == 502
    assert response.json()["detail"] == "Gemini could not generate a response."


@pytest.fixture
def mock_gemini(monkeypatch):
    mock = AsyncMock(return_value="Test response")
    monkeypatch.setattr(chat_routes, "generate_gemini_reply", mock)
    return mock
