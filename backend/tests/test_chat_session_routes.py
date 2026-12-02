import pytest
from unittest.mock import AsyncMock, MagicMock
from fastapi.testclient import TestClient

from backend.main import app
from backend.database.database import db_manager

client = TestClient(app)


@pytest.fixture
def mock_db(monkeypatch):
    mock = MagicMock()
    mock_collection = MagicMock()

    # Mock database collection methods
    mock.__getitem__.return_value = mock_collection
    mock_collection.update_one = AsyncMock(return_value=MagicMock(upserted_id="123", modified_count=1))
    mock_collection.find_one = AsyncMock(return_value={
        "_id": "60d5ec49f1b2c8b1f8e4e1a1",
        "hotel_id": 1,
        "session_id": "test-session-123",
        "started_at": "2026-11-12T00:00:00Z",
        "messages": [
            {
                "role": "guest",
                "content": "Hello hotel!",
                "created_at": "2026-11-12T00:00:00Z"
            }
        ]
    })
    mock_collection.delete_one = AsyncMock(return_value=MagicMock(deleted_count=1))

    mock_cursor = MagicMock()
    mock_cursor.sort.return_value = mock_cursor
    mock_cursor.skip.return_value = mock_cursor
    mock_cursor.limit.return_value = mock_cursor
    mock_cursor.to_list = AsyncMock(return_value=[
        {
            "_id": "60d5ec49f1b2c8b1f8e4e1a1",
            "hotel_id": 1,
            "session_id": "test-session-123",
            "started_at": "2026-11-12T00:00:00Z",
            "messages": []
        }
    ])
    mock_collection.find.return_value = mock_cursor

    monkeypatch.setattr(db_manager, "db", mock)
    return mock, mock_collection


def test_upsert_session_endpoint(mock_db):
    _, mock_collection = mock_db

    payload = {
        "hotel_id": 1,
        "messages": [
            {"role": "user", "text": "I want to book room 101, card is 4111 2222 3333 4444"}
        ]
    }
    response = client.put("/api/chat-sessions/session-xyz", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "session" in data
    mock_collection.update_one.assert_awaited_once()


def test_create_session_requires_email():
    response = client.post(
        "/api/chat-sessions",
        json={"session_id": "session-no-email", "hotel_id": 1, "messages": []},
    )
    assert response.status_code == 422


def test_create_session_endpoint_persists_email(mock_db):
    _, mock_collection = mock_db
    mock_collection.find_one.return_value = None

    response = client.post(
        "/api/chat-sessions",
        json={
            "session_id": "session-with-email",
            "hotel_id": 1,
            "email": "guest@example.com",
            "messages": [],
        },
    )
    assert response.status_code == 200
    assert response.json()["success"] is True
    mock_collection.update_one.assert_awaited_once()


def test_update_session_email_endpoint(mock_db):
    _, mock_collection = mock_db
    response = client.put(
        "/api/chat-sessions/session-xyz/email",
        json={"hotel_id": 1, "email": "updated@example.com"},
    )
    assert response.status_code == 200
    assert response.json()["success"] is True
    mock_collection.update_one.assert_awaited_once()


def test_upsert_session_endpoint_creates_missing_session(mock_db):
    _, mock_collection = mock_db
    mock_collection.find_one.return_value = None

    response = client.put(
        "/api/chat-sessions/session-race",
        json={"hotel_id": 1, "messages": []},
    )

    assert response.status_code == 200
    assert response.json()["success"] is True
    mock_collection.update_one.assert_awaited_once()


def test_append_message_endpoint(mock_db):
    _, mock_collection = mock_db

    payload = {
        "hotel_id": 1,
        "role": "guest",
        "text": "Can I have late check-out?"
    }
    response = client.post("/api/chat-sessions/session-xyz/messages", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    mock_collection.update_one.assert_awaited_once()


def test_list_sessions_endpoint(mock_db):
    response = client.get("/api/chat-sessions?hotel_id=1")
    assert response.status_code == 200
    data = response.json()
    assert "sessions" in data
    assert data["count"] == 1


def test_get_session_by_id_endpoint(mock_db):
    response = client.get("/api/chat-sessions/session-xyz?hotel_id=1")
    assert response.status_code == 200
    data = response.json()
    assert data["session"]["session_id"] == "test-session-123"


def test_delete_session_endpoint(mock_db):
    response = client.delete("/api/chat-sessions/session-xyz?hotel_id=1")
    assert response.status_code == 200
    assert response.json()["success"] is True
