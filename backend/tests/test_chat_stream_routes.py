from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient
import pytest

from backend.main import app
from backend.api import chat_stream_routes

client = TestClient(app)


def test_stream_chat_endpoint_yields_sse(monkeypatch):
    mock_active = MagicMock()
    mock_active.lock = MagicMock()
    mock_active.lock.__aenter__ = AsyncMock()
    mock_active.lock.__aexit__ = AsyncMock()
    mock_active.send_command = AsyncMock()

    async def fake_events():
        yield {"type": "status", "label": "checking_availability"}
        yield {"type": "final", "text": "Rooms are available."}
        yield {"type": "done"}

    mock_active.read_events = fake_events

    monkeypatch.setattr(
        chat_stream_routes.default_session_manager,
        "get_or_start",
        AsyncMock(return_value=mock_active),
    )
    monkeypatch.setattr("backend.db.database.db_manager.db", None)

    response = client.post(
        "/api/chat/stream",
        json={
            "session_id": "sess_stream_1",
            "hotel_id": 1,
            "message": "Are rooms free?",
        },
    )
    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    text = response.text
    assert "event: status" in text
    assert "checking_availability" in text
    assert "event: reply" in text
    assert "event: done" in text


def test_stream_chat_endpoint_returns_503_when_worker_cannot_start(monkeypatch):
    monkeypatch.setattr(
        chat_stream_routes.default_session_manager,
        "get_or_start",
        AsyncMock(side_effect=NotImplementedError("subprocesses are unsupported")),
    )

    response = client.post(
        "/api/chat/stream",
        json={
            "session_id": "sess_stream_worker_error",
            "hotel_id": 1,
            "message": "Are rooms free?",
        },
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Chat worker is temporarily unavailable. Please try again."


@pytest.mark.asyncio
async def test_record_guest_name_tool_saves_to_db():
    """record_guest_name tool persists guest name via state service inside the session process."""
    from backend.tools.default_agent_tools.common import SessionContext
    from backend.tools.default_agent_tools.booking_agent_tools import build_tools

    mock_state_service = MagicMock()
    mock_state_service.get_or_create = AsyncMock(return_value={"version": 1})
    mock_state_service.update_shared_state = AsyncMock(return_value={"version": 2})

    ctx = SessionContext(hotel_id=1, session_id="sess_test_guest")
    tools = build_tools(ctx)
    record_name_tool = next(t for t in tools if t.name == "record_guest_name")

    with patch(
        "backend.coordinator.state_service.default_state_service",
        mock_state_service,
    ):
        result = await record_name_tool.fn(guest_name="Jane Doe")

    assert result["success"] is True
    assert result["data"]["field"] == "guest_name"
    mock_state_service.update_shared_state.assert_called_once()
    call_kwargs = mock_state_service.update_shared_state.call_args.kwargs
    assert call_kwargs["updates"]["guest_name"] == "Jane Doe"
    assert call_kwargs["writer_name"] == "booking"


@pytest.mark.asyncio
async def test_record_guest_email_validates_format():
    """record_guest_email rejects invalid email without touching the DB."""
    from backend.tools.default_agent_tools.common import SessionContext
    from backend.tools.default_agent_tools.booking_agent_tools import build_tools

    ctx = SessionContext(hotel_id=1, session_id="sess_test_email")
    tools = build_tools(ctx)
    record_email_tool = next(t for t in tools if t.name == "record_guest_email")

    result = await record_email_tool.fn(guest_email="not-an-email")
    assert result["success"] is False
    assert result["error"]["code"] == "validation_error"


@pytest.mark.asyncio
async def test_record_guest_phone_validates_format():
    """record_guest_phone rejects invalid phone without touching the DB."""
    from backend.tools.default_agent_tools.common import SessionContext
    from backend.tools.default_agent_tools.booking_agent_tools import build_tools

    ctx = SessionContext(hotel_id=1, session_id="sess_test_phone")
    tools = build_tools(ctx)
    record_phone_tool = next(t for t in tools if t.name == "record_guest_phone")

    result = await record_phone_tool.fn(guest_phone="abc")
    assert result["success"] is False
    assert result["error"]["code"] == "validation_error"

