"""
Per-chat process entry point.
Launched by SessionManager as an isolated OS process per chat session.
Communicates with the host parent process via JSON Lines over stdio.
"""

from typing import Any
import argparse
import asyncio
import json
import logging
import sys

from backend.agents.coordinator.coordinator_agent import CoordinatorAgent
from backend.database.database import db_manager, connect_to_mongo, close_mongo_connection
from backend.tools.default_agent_tools.common import SessionContext
from backend.config import RUN_TIMEOUT_SECONDS
from backend.observability.langfuse import flush_langfuse, shutdown_langfuse

logger = logging.getLogger("coordinator_worker")


def _emit(event: dict[str, Any]) -> None:
    """Emits a JSON Line to stdout for the parent process to stream."""
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


async def run_worker_loop(hotel_id: int, session_id: str, language: str | None = None) -> None:
    """Standard IO event loop for the chat worker."""
    await connect_to_mongo()
    ctx = SessionContext(
        hotel_id=hotel_id,
        session_id=session_id,
        language=language,
        db=db_manager.db,
    )
    coordinator = CoordinatorAgent(ctx=ctx)

    try:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[bytes] = asyncio.Queue()

        def pump_stdin() -> None:
            for raw in iter(sys.stdin.buffer.readline, b""):
                loop.call_soon_threadsafe(queue.put_nowait, raw)
            loop.call_soon_threadsafe(queue.put_nowait, b"")

        import threading
        threading.Thread(target=pump_stdin, daemon=True).start()
        _emit({"type": "ready", "session_id": session_id, "hotel_id": hotel_id})

        while True:
            line_bytes = await queue.get()
            if not line_bytes:
                # EOF, parent closed connection
                break

            line = line_bytes.decode("utf-8").strip()
            if not line:
                continue

            try:
                req = json.loads(line)
            except json.JSONDecodeError:
                _emit({"type": "error", "code": "bad_json", "message": "Malformed JSON line received."})
                continue

            req_type = req.get("type")
            if req_type == "ping":
                _emit({"type": "pong"})
                continue

            if req_type == "stop":
                _emit({"type": "stopped"})
                break

            if req_type == "run":
                messages = req.get("messages", [])
                run_id = req.get("run_id", "run_1")

                def on_status_callback(label: str):
                    _emit({"type": "status", "run_id": run_id, "label": label})

                def on_reply_callback(chunk: str):
                    _emit({"type": "reply", "run_id": run_id, "text": chunk})

                try:
                    result = await asyncio.wait_for(
                        coordinator.run(
                            messages,
                            on_status=on_status_callback,
                            on_reply=on_reply_callback,
                        ),
                        timeout=RUN_TIMEOUT_SECONDS + 10,
                    )
                    for payload in result.get("ui_events", []):
                        _emit({"type": "ui", "run_id": run_id, "payload": payload})
                    _emit({
                        "type": "final",
                        "run_id": run_id,
                        "text": result.get("reply", ""),
                        "limit_reached": result.get("limit_reached"),
                    })
                    _emit({"type": "done", "run_id": run_id})
                except asyncio.TimeoutError:
                    _emit({
                        "type": "error",
                        "run_id": run_id,
                        "code": "llm_timeout",
                        "message": "Run exceeded time limit.",
                    })
                except Exception as exc:
                    logger.exception("Error executing run in worker process")
                    error_code = "worker_error"
                    error_message = str(exc)

                    if hasattr(exc, 'error_code'):
                        error_code = exc.error_code

                    _emit({
                        "type": "error",
                        "run_id": run_id,
                        "code": error_code,
                        "message": error_message
                    })
    finally:
        try:
            await close_mongo_connection()
        finally:
            flush_langfuse()
            shutdown_langfuse()


def main():
    parser = argparse.ArgumentParser(description="HotelMate Chat Session Worker Process")
    parser.add_argument("--hotel-id", type=int, required=True, help="Hotel ID")
    parser.add_argument("--session-id", type=str, required=True, help="Session UUID")
    parser.add_argument("--language", type=str, default=None, help="Initial language hint")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    try:
        asyncio.run(run_worker_loop(args.hotel_id, args.session_id, args.language))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
