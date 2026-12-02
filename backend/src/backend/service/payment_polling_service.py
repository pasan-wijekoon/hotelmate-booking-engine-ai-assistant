"""Backend payment-state polling, enabled only with a verified PMS contract."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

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
            self.poll_and_confirm(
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
                return {"success": False, "status": "status_unavailable"}
            if status == "paid":
                await self.state_service.apply_booking_updates(
                    hotel_id=hotel_id,
                    session_id=session_id,
                    updates={
                        "step": "paid",
                        "payment_status": "paid",
                        "recovery_status": "paid_not_confirmed",
                    },
                    writer_name="payment",
                    max_retries=3,
                )
                return {"success": False, "status": "paid_not_confirmed"}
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
