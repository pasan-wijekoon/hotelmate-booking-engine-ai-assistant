"""
Session Manager for Process-Level Session Isolation.
Spawns and manages dedicated worker subprocesses per chat session.
Enforces process concurrency caps, per-session locks, and idle reaping.
"""

from datetime import datetime, timezone
from typing import Any, AsyncGenerator
import asyncio
import json
import logging
import os
import socket
import sys

from backend.config import (
    BASE_DIR,
    CHAT_PROCESS_IDLE_TIMEOUT_SECONDS,
    MAX_CHAT_PROCESSES,
)
from backend.db.database import db_manager
from backend.models.chat_session import CoordinatorStatus
from backend.timing import timed

logger = logging.getLogger(__name__)


class SessionCapacityError(RuntimeError):
    pass


class WorkerStartupError(RuntimeError):
    pass


class ActiveProcess:
    """Wrapper holding process handle, lock, and IO queues."""

    def __init__(self, hotel_id: int, session_id: str, proc: asyncio.subprocess.Process):
        self.hotel_id = hotel_id
        self.session_id = session_id
        self.proc = proc
        self.lock = asyncio.Lock()
        self.last_active_at = datetime.now(timezone.utc)

    def is_alive(self) -> bool:
        return self.proc.returncode is None

    async def send_command(self, payload: dict[str, Any]) -> None:
        if not self.is_alive() or self.proc.stdin is None:
            raise RuntimeError(f"Worker process for session {self.session_id} is terminated.")
        data = (json.dumps(payload) + "\n").encode("utf-8")
        self.proc.stdin.write(data)
        await self.proc.stdin.drain()
        self.last_active_at = datetime.now(timezone.utc)

    async def read_events(self) -> AsyncGenerator[dict[str, Any], None]:
        if self.proc.stdout is None:
            return
        while True:
            line_bytes = await self.proc.stdout.readline()
            if not line_bytes:
                break
            line = line_bytes.decode("utf-8").strip()
            if not line:
                continue
            try:
                event = json.loads(line)
                yield event
                if event.get("type") in ("done", "stopped"):
                    break
            except json.JSONDecodeError:
                continue

    async def terminate(self) -> None:
        if self.is_alive():
            try:
                await self.send_command({"type": "stop"})
                await asyncio.wait_for(self.proc.wait(), timeout=2.0)
            except Exception:
                try:
                    self.proc.terminate()
                except ProcessLookupError:
                    pass


class SessionManager:
    """Singleton process-per-chat manager."""

    def __init__(self):
        self.processes: dict[str, ActiveProcess] = {}
        self.hostname = socket.gethostname()
        self._cleanup_task: asyncio.Task | None = None

    async def start_reaper(self) -> None:
        """Starts background idle process cleanup task."""
        if self._cleanup_task is None or self._cleanup_task.done():
            self._cleanup_task = asyncio.create_task(self._reaper_loop())

    async def stop_reaper(self) -> None:
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass

    async def _reaper_loop(self) -> None:
        while True:
            await asyncio.sleep(30.0)
            now = datetime.now(timezone.utc)
            to_remove = []
            for session_id, act_proc in list(self.processes.items()):
                idle_sec = (now - act_proc.last_active_at).total_seconds()
                if not act_proc.is_alive() or idle_sec > CHAT_PROCESS_IDLE_TIMEOUT_SECONDS:
                    to_remove.append(session_id)

            for sid in to_remove:
                await self.stop_session(sid)

    async def get_or_start(
        self,
        hotel_id: int,
        session_id: str,
        language: str | None = None,
    ) -> ActiveProcess:
        """Reuses live coordinator subprocess or spawns a new one."""
        if session_id in self.processes:
            act = self.processes[session_id]
            if act.is_alive():
                act.last_active_at = datetime.now(timezone.utc)
                return act
            # Dead process, remove
            del self.processes[session_id]

        if len(self.processes) >= MAX_CHAT_PROCESSES:
            raise SessionCapacityError("Max chat process capacity reached. Please try again in a few moments.")

        # Spawn isolated subprocess
        args = [
            sys.executable,
            "-m",
            "backend.coordinator.worker",
            "--hotel-id",
            str(hotel_id),
            "--session-id",
            session_id,
        ]
        if language:
            args.extend(["--language", language])

        # Allow-listed minimal environment
        clean_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "SYSTEMDRIVE": os.environ.get("SYSTEMDRIVE", ""),
            "HOMEDRIVE": os.environ.get("HOMEDRIVE", ""),
            "HOMEPATH": os.environ.get("HOMEPATH", ""),
            "USERPROFILE": os.environ.get("USERPROFILE", ""),
            "PYTHONPATH": os.environ.get("PYTHONPATH") or str(BASE_DIR / "src"),
            "HotelMate_PMS_BASE_URL": os.environ.get("HotelMate_PMS_BASE_URL", ""),
            "HotelMate_PMS_ACCESS_TOKEN": os.environ.get("HotelMate_PMS_ACCESS_TOKEN", ""),
            "MONGODB_URL": os.environ.get("MONGODB_URL", ""),
            "MONGODB_DB_NAME": os.environ.get("MONGODB_DB_NAME", ""),
            "OLLAMA_BASE_URL": os.environ.get("OLLAMA_BASE_URL", ""),
            "OLLAMA_CHAT_MODEL": os.environ.get("OLLAMA_CHAT_MODEL", ""),
            "OLLAMA_EMBEDDING_MODEL": os.environ.get("OLLAMA_EMBEDDING_MODEL", ""),
            "LLM_LOCAL": os.environ.get("LLM_LOCAL", ""),
            "LLM_CLOUD": os.environ.get("LLM_CLOUD", ""),
            "NVIDIA_API_KEY": os.environ.get("NVIDIA_API_KEY", ""),
            "NVIDIA_MODEL": os.environ.get("NVIDIA_MODEL", ""),
            "NVIDIA_BASE_URL": os.environ.get("NVIDIA_BASE_URL", ""),
        }

        try:
            with timed("session_manager.create_worker"):
                proc = await asyncio.create_subprocess_exec(
                    *args,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=clean_env,
                    cwd=str(BASE_DIR),
                )
        except (OSError, NotImplementedError) as exc:
            raise WorkerStartupError(
                f"Unable to create chat worker for session {session_id}: {exc}"
            ) from exc

        active = ActiveProcess(hotel_id=hotel_id, session_id=session_id, proc=proc)
        self.processes[session_id] = active

        # Update chat_sessions collection in DB
        db = db_manager.db
        if db is not None:
            await db["chat_sessions"].update_one(
                {"hotel_id": hotel_id, "session_id": session_id},
                {
                    "$set": {
                        "coordinator_pid": proc.pid,
                        "coordinator_host": self.hostname,
                        "coordinator_status": CoordinatorStatus.RUNNING.value,
                        "last_active_at": datetime.now(timezone.utc),
                    }
                },
                upsert=True,
            )

        # Wait for worker "ready" signal, and surface early exits instead of
        # leaving the request waiting on a dead subprocess.
        try:
            while True:
                if proc.returncode is not None:
                    stderr = await self._read_stderr(proc)
                    raise WorkerStartupError(
                        f"Chat worker exited before ready (code {proc.returncode})."
                        + (f" stderr: {stderr}" if stderr else "")
                    )

                try:
                    line_bytes = await asyncio.wait_for(
                        proc.stdout.readline(),
                        timeout=10.0,
                    )
                except asyncio.TimeoutError as exc:
                    raise WorkerStartupError(
                        "Chat worker did not become ready within 10 seconds."
                    ) from exc

                if not line_bytes:
                    await proc.wait()
                    stderr = await self._read_stderr(proc)
                    raise WorkerStartupError(
                        f"Chat worker closed its output before ready (code {proc.returncode})."
                        + (f" stderr: {stderr}" if stderr else "")
                    )

                try:
                    event = json.loads(line_bytes.decode("utf-8").strip())
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue

                if event.get("type") == "ready":
                    break
                if event.get("type") == "error":
                    raise WorkerStartupError(
                        f"Chat worker failed during startup: {event.get('message', 'unknown error')}"
                    )
        except WorkerStartupError:
            self.processes.pop(session_id, None)
            await active.terminate()
            raise

        return active

    @staticmethod
    async def _read_stderr(proc: asyncio.subprocess.Process) -> str:
        if proc.stderr is None:
            return ""
        try:
            data = await asyncio.wait_for(proc.stderr.read(), timeout=1.0)
        except (asyncio.TimeoutError, OSError):
            return ""
        return data.decode("utf-8", errors="replace").strip()

    async def stop_session(self, session_id: str) -> None:
        act = self.processes.pop(session_id, None)
        if act:
            await act.terminate()
            db = db_manager.db
            if db is not None:
                await db["chat_sessions"].update_one(
                    {"session_id": session_id},
                    {
                        "$set": {
                            "coordinator_status": CoordinatorStatus.STOPPED.value,
                            "coordinator_pid": None,
                        }
                    },
                )


# Default global session manager
default_session_manager = SessionManager()
