from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient
import asyncio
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
        yield {"type": "reply", "text": "Rooms "}
        yield {"type": "reply", "text": "are available."}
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


def test_stream_chat_endpoint_persists_messages_without_unsupported_upsert(monkeypatch):
    mock_active = MagicMock()
    mock_active.lock = MagicMock()
    mock_active.lock.__aenter__ = AsyncMock()
    mock_active.lock.__aexit__ = AsyncMock()
    mock_active.send_command = AsyncMock()

    async def fake_events():
        yield {"type": "final", "text": "A room is available."}
        yield {"type": "done"}

    mock_active.read_events = fake_events

    mock_collection = MagicMock()
    mock_collection.update_one = AsyncMock()
    mock_collection.find_one = AsyncMock(return_value={
        "hotel_id": 1,
        "session_id": "sess_persist",
        "messages": [],
    })
    mock_db = MagicMock()
    mock_db.__getitem__.return_value = mock_collection

    monkeypatch.setattr(
        chat_stream_routes.default_session_manager,
        "get_or_start",
        AsyncMock(return_value=mock_active),
    )
    monkeypatch.setattr(chat_stream_routes.db_manager, "db", mock_db)

    response = client.post(
        "/api/chat/stream",
        json={
            "session_id": "sess_persist",
            "hotel_id": 1,
            "message": "Is a room available?",
        },
    )

    assert response.status_code == 200
    assert "stream_error" not in response.text
    assert mock_collection.update_one.await_count == 2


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
async def test_stream_deadline_emits_timeout_and_stops_worker(monkeypatch):
    mock_active = MagicMock()
    mock_active.lock = MagicMock()
    mock_active.lock.__aenter__ = AsyncMock()
    mock_active.lock.__aexit__ = AsyncMock()
    mock_active.send_command = AsyncMock()

    async def fake_events(run_id):
        yield {"type": "tick"}

    mock_active.read_events = fake_events
    stop_session = AsyncMock()
    monkeypatch.setattr(
        chat_stream_routes.default_session_manager,
        "get_or_start",
        AsyncMock(return_value=mock_active),
    )
    monkeypatch.setattr(chat_stream_routes.default_session_manager, "stop_session", stop_session)
    monkeypatch.setattr("backend.db.database.db_manager.db", None)
    clock = {"current": 1000.0}

    def fake_monotonic():
        value = clock["current"]
        clock["current"] = 1076.0
        return value

    monkeypatch.setattr(chat_stream_routes.time, "monotonic", fake_monotonic)

    request = MagicMock()
    request.is_disconnected = AsyncMock(return_value=False)
    response = await chat_stream_routes.chat_stream_endpoint(
        chat_stream_routes.StreamChatRequest(
            session_id="deadline-session",
            hotel_id=1,
            message="Hello",
        ),
        request,
    )

    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk)
    await asyncio.sleep(0)

    text = "".join(chunks)
    assert "llm_timeout" in text
    stop_session.assert_awaited_once_with("deadline-session")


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
        "backend.service.state_service.default_state_service",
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

