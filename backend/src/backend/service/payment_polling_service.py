"""Backend payment-state polling, enabled only with a verified PMS contract."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from datetime import datetime, timezone

from backend.database.database import db_manager
from backend.service.pms_client import default_pms_client
from backend.service.state_service import StateService, default_state_service

logger = logging.getLogger(__name__)

PaymentStatusReader = Callable[[int, str], Awaitable[str | dict[str, Any]]]


class PaymentPollingService:
    def __init__(
        self,
        state_service: StateService | None = None,
        status_reader: PaymentStatusReader | None = None,
    ):
        self.state_service = state_service or default_state_service
        self.status_reader = status_reader
        self._tasks: set[asyncio.Task[dict[str, Any]]] = set()

    def start_polling(
        self,
        hotel_id: int,
        session_id: str,
        order_id: str,
        max_duration_seconds: int = 600,
        interval_seconds: int = 5,
    ) -> bool:
        """Start monitoring only when a verified PMS status reader is installed."""
        if self.status_reader is None:
            return False
        task = asyncio.create_task(
            self._start_and_poll(
                hotel_id=hotel_id,
                session_id=session_id,
                order_id=order_id,
                max_duration_seconds=max_duration_seconds,
                interval_seconds=interval_seconds,
            )
        )
        self._tasks.add(task)
        task.add_done_callback(self._polling_finished)
        return True

    async def _job_collection(self):
        db = self.state_service._db_client if getattr(self.state_service, "_db_client", None) is not None else db_manager.db
        if isinstance(db, dict):
            return db.get("payment_jobs")
        if db is not None:
            return db["payment_jobs"]
        return None

    async def _persist_job(
        self,
        hotel_id: int,
        session_id: str,
        order_id: str,
        status: str = "pending",
    ) -> None:
        collection = await self._job_collection()
        if collection is None:
            return
        now = datetime.now(timezone.utc)
        await collection.update_one(
            {"hotel_id": hotel_id, "session_id": session_id, "order_id": order_id},
            {"$set": {
                "hotel_id": hotel_id,
                "session_id": session_id,
                "order_id": order_id,
                "status": status,
                "updated_at": now,
            }, "$setOnInsert": {"created_at": now}},
            upsert=True,
        )

    async def _start_and_poll(
        self,
        hotel_id: int,
        session_id: str,
        order_id: str,
        max_duration_seconds: int,
        interval_seconds: int,
    ) -> dict[str, Any]:
        await self._persist_job(hotel_id, session_id, order_id)
        result = await self.poll_and_confirm(
            hotel_id=hotel_id,
            session_id=session_id,
            order_id=order_id,
            max_duration_seconds=max_duration_seconds,
            interval_seconds=interval_seconds,
        )
        await self._persist_job(hotel_id, session_id, order_id, status=result["status"])
        return result

    async def recover_pending_jobs(self) -> int:
        """Resume persisted pending polling jobs after API/worker restart."""
        collection = await self._job_collection()
        if collection is None:
            return 0
        cursor = collection.find({"status": "pending"})
        jobs = await cursor.to_list(length=100)
        resumed = 0
        for job in jobs:
            if not self.status_reader:
                continue
            if self.start_polling(
                hotel_id=int(job["hotel_id"]),
                session_id=str(job["session_id"]),
                order_id=str(job["order_id"]),
            ):
                resumed += 1
        return resumed

    def _polling_finished(self, task: asyncio.Task[dict[str, Any]]) -> None:
        self._tasks.discard(task)
        try:
            task.result()
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Background payment polling failed unexpectedly.")

    async def check_payment_status(self, hotel_id: int, order_id: str) -> str:
        if self.status_reader is None:
            return "unavailable"
        try:
            result = await self.status_reader(hotel_id, order_id)
        except Exception as exc:
            logger.warning("PMS payment-status lookup failed (%s).", type(exc).__name__)
            return "unavailable"

        if isinstance(result, dict):
            raw_status = result.get("paymentStatus") or result.get("payment_status")
        else:
            raw_status = result
        status = str(raw_status or "").strip().casefold()
        if status in {"paid", "settled", "success"}:
            return "paid"
        if status in {"failed", "cancelled", "rejected", "expired"}:
            return "failed"
        if status in {"pending", "processing", "unpaid"}:
            return "pending"
        return "unavailable"

    async def poll_and_confirm(
        self,
        hotel_id: int,
        session_id: str,
        order_id: str,
        max_duration_seconds: int = 600,
        interval_seconds: int = 5,
    ) -> dict[str, Any]:
        """Poll an authoritative status reader; never trust browser return data."""
        if self.status_reader is None:
            return {"success": False, "status": "status_unavailable"}

        elapsed = 0
        while elapsed < max_duration_seconds:
            await asyncio.sleep(interval_seconds)
            elapsed += interval_seconds
            status = await self.check_payment_status(hotel_id, order_id)

            if status == "unavailable":
                continue
            if status == "paid":
                state = await self.state_service.get_state(session_id, hotel_id=hotel_id)
                state_data = state.model_dump(mode="json") if hasattr(state, "model_dump") else (state or {})
                flow = (state_data.get("booking_flow") or {}) if isinstance(state_data, dict) else {}
                reservation_id = flow.get("pms_reservation_id")
                try:
                    if not reservation_id:
                        raise ValueError("PMS reservation ID is missing.")
                    confirmation = await default_pms_client.update_reservation_status(
                        int(reservation_id),
                        "confirmed",
                    )
                    if confirmation.get("success") is False:
                        raise RuntimeError("PMS rejected reservation confirmation.")
                except Exception:
                    logger.exception(
                        "PMS reservation confirmation failed for reservation %s",
                        reservation_id,
                    )
                    await self.state_service.apply_booking_updates(
                        hotel_id=hotel_id,
                        session_id=session_id,
                        updates={
                            "payment_status": "paid",
                            "recovery_status": "paid_not_confirmed",
                        },
                        writer_name="payment",
                        max_retries=3,
                    )
                    return {"success": False, "status": "paid_not_confirmed"}
                await self.state_service.apply_booking_updates(
                    hotel_id=hotel_id,
                    session_id=session_id,
                    updates={
                        "step": "booked",
                        "payment_status": "paid",
                        "recovery_status": "resolved",
                    },
                    writer_name="payment",
                    max_retries=3,
                )
                return {"success": True, "status": "booked"}
            if status == "failed":
                await self.state_service.apply_booking_updates(
                    hotel_id=hotel_id,
                    session_id=session_id,
                    updates={"payment_status": "failed"},
                    writer_name="payment",
                    max_retries=3,
                )
                return {"success": False, "status": "payment_failed"}

        await self.state_service.apply_booking_updates(
            hotel_id=hotel_id,
            session_id=session_id,
            updates={"recovery_status": "unpaid_tentative"},
            writer_name="payment",
            max_retries=3,
        )
        return {"success": False, "status": "timed_out"}


default_payment_polling_service = PaymentPollingService()
