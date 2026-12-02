from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any

from backend.config import PAYMENT_RETURN_URL
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    booking_summary_hash,
    error_envelope,
    success_envelope,
)


def _money(value: Any) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("total_amount must be a valid amount.") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError("total_amount must be greater than zero.")
    rounded = amount.quantize(Decimal("0.01"))
    if rounded <= 0:
        raise ValueError("total_amount must be at least one cent.")
    return rounded


def _get(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)


def _normalized_step(value: Any) -> str:
    step = str(value or "").strip()
    return step.rsplit(".", 1)[-1].casefold()


def _customer_info(shared: Any) -> dict[str, str] | None:
    name = str(_get(shared, "guest_name") or "").strip()
    email = str(_get(shared, "guest_email") or "").strip()
    phone = str(_get(shared, "guest_phone") or "").strip()
    parts = name.split(maxsplit=1)
    customer = {
        key: value
        for key, value in (
            ("firstname", parts[0] if parts else ""),
            ("lastname", parts[1] if len(parts) > 1 else ""),
            ("email", email),
            ("phoneNumber", phone),
        )
        if value
    }
    return customer or None


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build context-bound payment tools with state and confirmation checks."""

    async def check_payment_gateways() -> dict[str, Any]:
        try:
            gateways = await ctx.pms.get_hotel_ipg(ctx.hotel_id)
        except Exception:
            return error_envelope(
                "gateway_lookup_failed",
                "Payment gateway availability could not be checked.",
                kind="transient",
                retryable=True,
            )

        has_payplus = any(
            str(gateway.get("ipgName") or "").strip().casefold() == "payplus"
            and gateway.get("isIPGActive", True) is not False
            for gateway in gateways
        )
        return success_envelope({
            "has_payplus": has_payplus,
            "action": "create_payment_link" if has_payplus else "contact_hotel",
        })

    async def create_payment_link(
        booking_summary: dict[str, Any],
        confirmation_token: str,
        order_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a hosted link for the unchanged, confirmed tentative booking."""
        from backend.service.payplus_payment_service import (
            PayPlusPaymentError,
            PayPlusPaymentService,
        )
        from backend.service.payment_polling_service import default_payment_polling_service
        from backend.service.state_service import default_state_service

        if not isinstance(booking_summary, dict) or not booking_summary:
            return error_envelope("validation_error", "A booking summary is required.")
        summary_hotel_id = booking_summary.get("hotel_id")
        if (
            isinstance(summary_hotel_id, bool)
            or not isinstance(summary_hotel_id, int)
            or summary_hotel_id != ctx.hotel_id
        ):
            return error_envelope("validation_error", "The booking summary belongs to another hotel.")
        if (
            booking_summary.get("confirmation_token") != confirmation_token
            or booking_summary_hash(booking_summary) != confirmation_token
        ):
            return error_envelope(
                "confirmation_mismatch",
                "The booking summary must be explicitly confirmed and unchanged.",
                kind="business_rule",
            )

        try:
            state = await default_state_service.get_state(ctx.session_id, hotel_id=ctx.hotel_id)
        except Exception:
            return error_envelope(
                "booking_state_unavailable",
                "The confirmed booking could not be verified.",
                kind="transient",
                retryable=True,
            )

        flow = _get(state, "booking_flow", {})
        shared = _get(state, "shared", {})
        if (
            state is None
            or _normalized_step(_get(flow, "step")) != "tentative_booked"
            or _get(flow, "summary_hash") != confirmation_token
        ):
            return error_envelope(
                "precondition_failed",
                "Payment requires the current confirmed summary and a tentative reservation.",
                kind="business_rule",
            )

        expected_order_id = str(
            _get(flow, "pms_reservation_no") or _get(flow, "pms_reservation_id") or ""
        ).strip()
        if not expected_order_id:
            return error_envelope("validation_error", "The tentative reservation reference is missing.")
        if order_id is not None and order_id.strip() != expected_order_id:
            return error_envelope(
                "reservation_mismatch",
                "The payment order must match the tentative reservation.",
                kind="business_rule",
            )

        try:
            amount = _money(booking_summary.get("total_amount"))
            currency = booking_summary.get("currency_code")
            if not isinstance(currency, str) or not re.fullmatch(r"[A-Za-z]{3}", currency.strip()):
                raise ValueError("currency_code must be a three-letter currency code.")
            quote_amount = _get(flow, "quote_amount")
            if quote_amount is None or Decimal(str(quote_amount)) != amount:
                raise ValueError("The payment amount does not match the confirmed quote.")
            service = PayPlusPaymentService(pms_client=ctx.pms)
            payment_url = await service.create_payment_session(
                hotel_id=ctx.hotel_id,
                order_id=expected_order_id,
                amount=amount,
                currency=currency,
                redirect_url=PAYMENT_RETURN_URL,
                customer_info=_customer_info(shared),
            )
        except (InvalidOperation, ValueError, PayPlusPaymentError) as exc:
            return error_envelope("payment_link_failed", str(exc), kind="business_rule")

        try:
            await default_state_service.apply_booking_updates(
                hotel_id=ctx.hotel_id,
                session_id=ctx.session_id,
                updates={"payment_status": "pending", "payment_ref": expected_order_id},
                writer_name="payment",
                max_retries=3,
            )
        except Exception:
            return error_envelope(
                "payment_state_update_failed",
                "The payment link was created, but its pending status could not be saved. Contact the hotel before paying.",
                kind="transient",
                retryable=True,
            )

        tracking_started = default_payment_polling_service.start_polling(
            hotel_id=ctx.hotel_id,
            session_id=ctx.session_id,
            order_id=expected_order_id,
        )
        return success_envelope(
            data={
                "payment_url": payment_url,
                "order_id": expected_order_id,
                "amount": str(amount),
                "currency": currency.strip().upper(),
                "status": "pending",
                "tracking_status": "started" if tracking_started else "unavailable",
            },
        )

    return [
        ToolDefinition(
            name="check_payment_gateways",
            description=(
                "Checks whether the hotel's active payment gateway is PayPlus. "
                "Inputs: none. Output: has_payplus and next action."
            ),
            fn=check_payment_gateways,
        ),
        ToolDefinition(
            name="create_payment_link",
            description=(
                "Creates a hosted PayPlus payment link for the current unchanged, confirmed tentative booking. "
                "Inputs: booking_summary (object), confirmation_token (string), order_id (optional string). "
                "Output: payment_url, order metadata, and pending status."
            ),
            fn=create_payment_link,
        ),
    ]
