"""
Background payment polling and booking confirmation engine.
Monitors payment status independently of open chat sessions, confirming
tentative reservations upon successful settlement per ADR-015 and ADR-029.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
from typing import Any

from backend.coordinator.state_service import default_state_service, StateService
from backend.service.pms_client import PmsClient, PmsError

logger = logging.getLogger(__name__)


class PaymentPollingService:
    def __init__(
        self,
        pms_client: PmsClient | None = None,
        state_service: StateService | None = None,
    ):
        self.pms = pms_client or PmsClient()
        self.state_service = state_service or default_state_service

    async def check_payment_status(self, hotel_id: int, order_id: str) -> str:
        """
        Polls payment or reservation status from PMS.
        Returns: 'paid', 'pending', or 'failed'.
        """
        try:
            # Query reservation status or payment records from PMS
            res = await self.pms.get_json(f"/api/reservation/{order_id}")
            status = str(res.get("status") or res.get("paymentStatus") or "").casefold()
            if status in ("paid", "confirmed", "settled", "success"):
                return "paid"
            if status in ("failed", "cancelled", "rejected"):
                return "failed"
            return "pending"
        except PmsError as exc:
            logger.warning("Error checking payment status for %s: %s", order_id, exc)
            return "pending"

    async def confirm_reservation_in_pms(
        self,
        hotel_id: int,
        order_id: str,
        idempotency_key: str,
    ) -> bool:
        """
        Confirms a tentative reservation in the PMS upon payment settlement.
        """
        try:
            # Confirm via booking-feed status update or reservation status patch
            payload = {
                "hotel_id": hotel_id,
                "reservation_id": order_id,
                "status": "confirmed",
                "idempotency_key": idempotency_key,
            }
            await self.pms.post_json(
                "/api/reservation/booking-feed",
                json_data={"data": [{"attributes": payload}]},
            )
            return True
        except Exception as exc:
            logger.error("Failed to confirm reservation %s in PMS: %s", order_id, exc)
            return False

    async def poll_and_confirm(
        self,
        hotel_id: int,
        session_id: str,
        order_id: str,
        idempotency_key: str,
        max_duration_seconds: int = 600,
        interval_seconds: int = 5,
    ) -> dict[str, Any]:
        """
        Background loop polling payment status and confirming tentative reservation.
        """
        elapsed = 0
        while elapsed < max_duration_seconds:
            await asyncio.sleep(interval_seconds)
            elapsed += interval_seconds

            status = await self.check_payment_status(hotel_id, order_id)
            if status == "paid":
                # 1. Update state to paid
                doc = await self.state_service.get_or_create(hotel_id, session_id)
                await self.state_service.update_booking_flow(
                    hotel_id=hotel_id,
                    session_id=session_id,
                    expected_version=doc.get("version", 1),
                    updates={
                        "step": "paid",
                        "payment_status": "paid",
                    },
                    writer_name="payment",
                )

                # 2. Confirm tentative booking in PMS (with retry budget)
                confirmed = False
                for retry in range(3):
                    if await self.confirm_reservation_in_pms(hotel_id, order_id, idempotency_key):
                        confirmed = True
                        break
                    await asyncio.sleep(2)

                doc = await self.state_service.get_or_create(hotel_id, session_id)
                if confirmed:
                    await self.state_service.update_booking_flow(
                        hotel_id=hotel_id,
                        session_id=session_id,
                        expected_version=doc.get("version", 1),
                        updates={
                            "step": "booked",
                            "recovery_status": "none",
                        },
                        writer_name="payment",
                    )
                    return {"success": True, "status": "booked"}
                else:
                    await self.state_service.update_booking_flow(
                        hotel_id=hotel_id,
                        session_id=session_id,
                        expected_version=doc.get("version", 1),
                        updates={
                            "recovery_status": "paid_not_confirmed",
                        },
                        writer_name="payment",
                    )
                    return {"success": False, "status": "paid_not_confirmed"}

            if status == "failed":
                doc = await self.state_service.get_or_create(hotel_id, session_id)
                await self.state_service.update_booking_flow(
                    hotel_id=hotel_id,
                    session_id=session_id,
                    expected_version=doc.get("version", 1),
                    updates={
                        "payment_status": "failed",
                    },
                    writer_name="payment",
                )
                return {"success": False, "status": "payment_failed"}

        # Timeout reached: mark unpaid_tentative
        doc = await self.state_service.get_or_create(hotel_id, session_id)
        current_flow = doc.get("booking_flow") or {}
        if current_flow.get("payment_status") != "paid":
            await self.state_service.update_booking_flow(
                hotel_id=hotel_id,
                session_id=session_id,
                expected_version=doc.get("version", 1),
                updates={
                    "recovery_status": "unpaid_tentative",
                },
                writer_name="payment",
            )
        return {"success": False, "status": "timed_out"}


default_payment_polling_service = PaymentPollingService()
