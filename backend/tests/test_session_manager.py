from unittest.mock import AsyncMock, MagicMock
import asyncio
import pytest

from backend.agents.default.coordinator.session_manager import (
    ActiveProcess,
    SessionManager,
    SessionCapacityError,
    WorkerStartupError,
)
from backend.config import BASE_DIR


@pytest.mark.asyncio
async def test_chat_worker_initializes_and_closes_mongodb(monkeypatch):
    import sys
    from types import SimpleNamespace

    import backend.agents.default.coordinator.worker as worker_module

    connected = []
    closed = []
    captured_context = []
    fake_db = object()

    async def fake_connect():
        connected.append(True)
        worker_module.db_manager.db = fake_db

    async def fake_close():
        closed.append(True)
        worker_module.db_manager.db = None

    class FakeCoordinator:
        def __init__(self, ctx):
            captured_context.append(ctx)

    monkeypatch.setattr(worker_module, "connect_to_mongo", fake_connect)
    monkeypatch.setattr(worker_module, "close_mongo_connection", fake_close)
    monkeypatch.setattr(worker_module, "CoordinatorAgent", FakeCoordinator)
    monkeypatch.setattr(
        sys,
        "stdin",
        SimpleNamespace(buffer=SimpleNamespace(readline=lambda: b"")),
    )

    await worker_module.run_worker_loop(1, "mongo-worker-test")

    assert connected == [True]
    assert closed == [True]
    assert captured_context[0].db is fake_db


@pytest.mark.asyncio
async def test_session_manager_process_spawning_and_isolation(monkeypatch):
    sm = SessionManager()
    typed_worker_settings = (
        "RUN_TIMEOUT_SECONDS",
        "MAX_COORDINATOR_STEPS",
        "MAX_DELEGATIONS_PER_RUN",
        "MAX_IDENTICAL_TOOL_CALLS",
        "LLM_MAX_RETRIES",
        "LLM_RETRY_DELAY",
        "LLM_CONNECT_TIMEOUT_SECONDS",
        "LLM_READ_TIMEOUT_SECONDS",
        "TOOL_TIMEOUT_SECONDS",
        "MAX_CHAT_HISTORY_MESSAGES",
    )
    for setting in typed_worker_settings:
        monkeypatch.delenv(setting, raising=False)
    monkeypatch.setenv("MAX_DELEGATIONS_PER_RUN", "7")
    monkeypatch.setenv("LLM_RETRY_DELAY", "")
    monkeypatch.setenv("HotelMate_PMS_BASE_URL", "https://pms.example")
    monkeypatch.setenv("HotelMate_PMS_ACCESS_TOKEN", "test-pms-token")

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
    monkeypatch.setattr("backend.database.database.db_manager.db", None)

    active = await sm.get_or_start(hotel_id=1, session_id="sess_1")
    assert active.proc.pid == 9999
    assert active.session_id == "sess_1"
    assert sm.processes["sess_1"] is active
    subprocess_kwargs = asyncio.create_subprocess_exec.call_args.kwargs
    assert subprocess_kwargs["cwd"] == str(BASE_DIR)
    assert "USERPROFILE" in subprocess_kwargs["env"]
    assert "LLM_LOCAL" not in subprocess_kwargs["env"]
    assert "LLM_CLOUD" not in subprocess_kwargs["env"]
    assert "NVIDIA_API_KEY" in subprocess_kwargs["env"]
    assert "NVIDIA_MODEL" in subprocess_kwargs["env"]
    assert "NVIDIA_BASE_URL" in subprocess_kwargs["env"]
    assert subprocess_kwargs["env"]["HotelMate_PMS_BASE_URL"] == "https://pms.example"
    assert subprocess_kwargs["env"]["HotelMate_PMS_ACCESS_TOKEN"] == "test-pms-token"
    for setting in typed_worker_settings:
        if setting == "MAX_DELEGATIONS_PER_RUN":
            assert subprocess_kwargs["env"][setting] == "7"
        else:
            assert setting not in subprocess_kwargs["env"]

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
    monkeypatch.setattr("backend.agents.default.coordinator.session_manager.MAX_CHAT_PROCESSES", 1)

    mock_proc = MagicMock()
    mock_proc.returncode = None
    mock_proc.stdout.readline = AsyncMock(return_value=b'{"type": "ready"}\n')

    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=mock_proc))
    monkeypatch.setattr("backend.database.database.db_manager.db", None)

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
async def test_read_events_rejects_stale_run_and_correlates_done():
    mock_proc = MagicMock()
    mock_proc.returncode = None
    mock_proc.stdout.readline = AsyncMock(side_effect=[
        b'{"type": "final", "run_id": "old-run", "text": "stale"}\n',
        b'{"type": "done", "run_id": "old-run"}\n',
        b'{"type": "status", "run_id": "current-run", "label": "checking"}\n',
        b'{"type": "final", "run_id": "current-run", "text": "fresh"}\n',
        b'{"type": "done", "run_id": "current-run"}\n',
    ])
    active = ActiveProcess(1, "correlation-session", mock_proc)

    events = [event async for event in active.read_events("current-run")]

    assert [event["type"] for event in events] == ["status", "final", "done"]
    assert events[1]["text"] == "fresh"


@pytest.mark.asyncio
async def test_read_events_reports_stdout_eof_as_worker_exited():
    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.stdout.readline = AsyncMock(return_value=b"")
    active = ActiveProcess(1, "eof-session", mock_proc)

    events = [event async for event in active.read_events("run-1")]

    assert events == [{
        "type": "error",
        "code": "worker_exited",
        "message": "Chat worker exited.",
    }]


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
    monkeypatch.setattr("backend.database.database.db_manager.db", None)

    with pytest.raises(WorkerStartupError, match="exited before ready"):
        await sm.get_or_start(hotel_id=1, session_id="failed-session")

    assert "failed-session" not in sm.processes