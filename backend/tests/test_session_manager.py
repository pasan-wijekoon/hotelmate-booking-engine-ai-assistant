from unittest.mock import AsyncMock, MagicMock
import asyncio
import pytest

from backend.coordinator.session_manager import (
    ActiveProcess,
    SessionManager,
    SessionCapacityError,
    WorkerStartupError,
)
from backend.config import BASE_DIR


@pytest.mark.asyncio
async def test_session_manager_process_spawning_and_isolation(monkeypatch):
    sm = SessionManager()

    # Mock subprocess creation
    mock_stdin = AsyncMock()
    mock_stdin.drain = AsyncMock()
    mock_stdin.write = MagicMock()

    async def fake_reader(lines):
        for line in lines:
            yield line.encode("utf-8") + b"\n"

    mock_stdout = MagicMock()
    mock_stdout.readline = AsyncMock(side_effect=[
        b'{"type": "ready", "session_id": "sess_1"}\n',
        b'{"type": "status", "label": "checking"}\n',
        b'{"type": "final", "text": "Rooms are available"}\n',
        b'{"type": "done"}\n',
        b'',
    ])

    mock_proc = MagicMock()
    mock_proc.pid = 9999
    mock_proc.returncode = None
    mock_proc.stdin = mock_stdin
    mock_proc.stdout = mock_stdout
    mock_proc.wait = AsyncMock(return_value=0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=mock_proc))
    monkeypatch.setattr("backend.db.database.db_manager.db", None)

    active = await sm.get_or_start(hotel_id=1, session_id="sess_1")
    assert active.proc.pid == 9999
    assert active.session_id == "sess_1"
    assert sm.processes["sess_1"] is active
    subprocess_kwargs = asyncio.create_subprocess_exec.call_args.kwargs
    assert subprocess_kwargs["cwd"] == str(BASE_DIR)
    assert "USERPROFILE" in subprocess_kwargs["env"]
    assert "LLM_LOCAL" in subprocess_kwargs["env"]
    assert "LLM_CLOUD" in subprocess_kwargs["env"]
    assert "OPENROUTER_API_KEY" in subprocess_kwargs["env"]
    assert "OPENROUTER_MODEL" in subprocess_kwargs["env"]
    assert "OPENROUTER_BASE_URL" in subprocess_kwargs["env"]

    # Send a run command
    await active.send_command({"type": "run", "messages": [{"role": "user", "content": "hi"}]})
    assert mock_stdin.write.called

    # Collect events
    events = []
    async for ev in active.read_events():
        events.append(ev)

    assert len(events) == 3
    assert events[0]["type"] == "status"
    assert events[1]["type"] == "final"
    assert events[2]["type"] == "done"

    # Terminate session
    await sm.stop_session("sess_1")
    assert "sess_1" not in sm.processes


@pytest.mark.asyncio
async def test_session_capacity_limit(monkeypatch):
    sm = SessionManager()
    monkeypatch.setattr("backend.coordinator.session_manager.MAX_CHAT_PROCESSES", 1)

    mock_proc = MagicMock()
    mock_proc.returncode = None
    mock_proc.stdout.readline = AsyncMock(return_value=b'{"type": "ready"}\n')

    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=mock_proc))
    monkeypatch.setattr("backend.db.database.db_manager.db", None)

    await sm.get_or_start(hotel_id=1, session_id="s1")

    with pytest.raises(SessionCapacityError):
        await sm.get_or_start(hotel_id=1, session_id="s2")


@pytest.mark.asyncio
async def test_read_events_drains_output_after_worker_exit():
    sm = SessionManager()
    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.stdout.readline = AsyncMock(side_effect=[
        b'{"type": "final", "text": "Complete"}\n',
        b'{"type": "done"}\n',
        b"",
    ])
    active = ActiveProcess(1, "exited-session", mock_proc)

    events = [event async for event in active.read_events()]

    assert [event["type"] for event in events] == ["final", "done"]


@pytest.mark.asyncio
async def test_session_manager_reports_worker_exit_before_ready(monkeypatch):
    sm = SessionManager()
    mock_proc = MagicMock()
    mock_proc.pid = 1001
    mock_proc.returncode = 1
    mock_proc.stdin = None
    mock_proc.stdout.readline = AsyncMock(return_value=b"")
    mock_proc.stderr.read = AsyncMock(return_value=b"ImportError: broken worker")
    mock_proc.wait = AsyncMock(return_value=1)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=mock_proc))
    monkeypatch.setattr("backend.db.database.db_manager.db", None)

    with pytest.raises(WorkerStartupError, match="exited before ready"):
        await sm.get_or_start(hotel_id=1, session_id="failed-session")

    assert "failed-session" not in sm.processes
