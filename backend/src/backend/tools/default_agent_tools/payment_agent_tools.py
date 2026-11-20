from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlparse

import httpx

from backend.config import PMS_ACCESS_TOKEN, PMS_API_BASE_URL


class PayPlusPaymentError(RuntimeError):
    """Raised when the HotelMate payment contract cannot be used safely."""


async def fetch_hotel_ipg(hotel_id: int) -> list[dict[str, Any]]:
    if not PMS_API_BASE_URL:
        raise PayPlusPaymentError("HotelMate PMS base URL is not configured.")
    if not PMS_ACCESS_TOKEN:
        raise PayPlusPaymentError("HotelMate PMS access token is not configured.")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{PMS_API_BASE_URL}/api/hotelipg",
                params={"hotelId": hotel_id},
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {PMS_ACCESS_TOKEN}",
                },
            )
    except httpx.RequestError as exc:
        raise PayPlusPaymentError("Unable to connect to the HotelMate PMS.") from exc

    if not response.is_success:
        raise PayPlusPaymentError(
            f"HotelMate PMS payment-gateway lookup failed with HTTP {response.status_code}."
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise PayPlusPaymentError(
            "HotelMate PMS returned invalid payment-gateway JSON."
        ) from exc

    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("data", "result", "items", "hotelIPGs"):
            if isinstance(payload.get(key), list):
                return [item for item in payload[key] if isinstance(item, dict)]
        return [payload]
    raise PayPlusPaymentError("HotelMate PMS returned invalid payment-gateway data.")


async def create_payplus_payment_session(payload: dict[str, Any]) -> str:
    """Create a PayPlus session through the HotelMate API and return data.link."""
    if not PMS_API_BASE_URL:
        raise PayPlusPaymentError("HotelMate PMS base URL is not configured.")
    if not PMS_ACCESS_TOKEN:
        raise PayPlusPaymentError("HotelMate PMS access token is not configured.")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{PMS_API_BASE_URL}/api/payplus/payment-session",
                json=payload,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {PMS_ACCESS_TOKEN}",
                },
            )
    except httpx.RequestError as exc:
        raise PayPlusPaymentError(
            "Unable to connect to the HotelMate payment service."
        ) from exc

    if not response.is_success:
        raise PayPlusPaymentError(
            f"PayPlus payment-session creation failed with HTTP {response.status_code}."
        )
    try:
        data = response.json()
    except ValueError as exc:
        raise PayPlusPaymentError("PayPlus returned invalid payment-session JSON.") from exc

    result = data.get("result") if isinstance(data, dict) else None
    details = data.get("data") if isinstance(data, dict) else None
    payment_url = details.get("link") if isinstance(details, dict) else None
    payment_url = payment_url.strip() if isinstance(payment_url, str) else None
    parsed_url = urlparse(payment_url or "")
    if (
        str(result or "").strip().casefold() != "success"
        or not payment_url
        or parsed_url.scheme not in ("http", "https")
        or not parsed_url.netloc
    ):
        raise PayPlusPaymentError(
            "PayPlus payment-session response was unsuccessful or did not "
            "include a valid checkout URL in data.link."
        )
    return payment_url


def _money(value: Any) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("total_amount must be a valid amount.") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError("total_amount must be greater than zero.")
    return amount.quantize(Decimal("0.01"))


def _https_url(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a valid HTTP(S) URL.")
    parsed = urlparse(value.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"{field_name} must be a valid HTTP(S) URL.")
    return value.strip()


def _customer_info(value: Any) -> dict[str, str] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("customer_info must be an object.")
    forbidden = {"card", "card_number", "cvv", "cvc", "pin", "security_code"}
    if forbidden.intersection(value):
        raise ValueError("Payment-card data must never be supplied to the Payment agent.")
    allowed = ("firstname", "lastname", "email", "phoneNumber", "dialCode")
    result = {
        key: str(value[key]).strip()
        for key in allowed
        if value.get(key) is not None and str(value[key]).strip()
    }
    return result or None


async def create_payplus_session(
    booking_summary: dict[str, Any],
    confirmation_token: str,
    order_id: str,
    redirect_url: str,
    customer_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create one hosted PayPlus session for an unchanged confirmed booking."""
    if not isinstance(booking_summary, dict) or not booking_summary:
        return {"success": False, "error": "A booking summary is required.", "payment_url": None}
    if confirmation_token != booking_summary.get("confirmation_token"):
        return {
            "success": False,
            "error": "The booking summary must be explicitly confirmed and unchanged.",
            "payment_url": None,
        }
    if not isinstance(order_id, str) or not order_id.strip():
        return {"success": False, "error": "order_id is required.", "payment_url": None}

    try:
        hotel_id = booking_summary.get("hotel_id")
        if isinstance(hotel_id, bool) or not isinstance(hotel_id, int) or hotel_id <= 0:
            raise ValueError("hotel_id must be a positive integer.")
        amount = _money(booking_summary.get("total_amount"))
        currency = booking_summary.get("currency_code")
        if not isinstance(currency, str) or not currency.strip():
            raise ValueError("currency_code is required.")
        redirect_url = _https_url(redirect_url, "redirect_url")
        customer = _customer_info(customer_info)
    except ValueError as exc:
        return {"success": False, "error": str(exc), "payment_url": None}

    gateways = await fetch_hotel_ipg(hotel_id)
    payplus = next(
        (
            gateway
            for gateway in gateways
            if str(gateway.get("ipgName") or "").strip().casefold() == "payplus"
        ),
        None,
    )
    if payplus is None:
        return {
            "success": False,
            "error": "No PayPlus payment link is configured for this hotel.",
            "payment_url": None,
        }

    payload: dict[str, Any] = {
        "hotelId": hotel_id,
        "currency": currency.strip().upper(),
        "amount": float(amount),
        "orderId": order_id.strip(),
        "description": f"Hotel reservation {order_id.strip()}",
        "redirectUrl": redirect_url,
    }
    if customer:
        payload["customerInfo"] = customer

    try:
        payment_url = await create_payplus_payment_session(payload)
    except PayPlusPaymentError as exc:
        return {"success": False, "error": str(exc), "payment_url": None}

    return {
        "success": True,
        "payment_url": payment_url,
        "order_id": order_id.strip(),
        "amount": str(amount),
        "currency": currency.strip().upper(),
    }


from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    success_envelope,
)


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build context-bound payment tools."""
    hotel_id = ctx.hotel_id

    async def create_payment_link(
        booking_summary: dict[str, Any],
        confirmation_token: str,
        order_id: str | None = None,
        redirect_url: str = "https://hotelmate.app/booking/complete",
        customer_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Creates a PayPlus payment session URL for the booking.
        Validates that a tentative booking exists and initiates background confirmation tracking.
        """
        from backend.coordinator.state_service import default_state_service
        try:
            doc = await default_state_service.get_or_create(hotel_id, ctx.session_id)
            flow = doc.get("booking_flow") or {}
            shared = doc.get("shared") or {}

            # Precondition: must have a tentative booking
            if flow.get("step") != "tentative_booked":
                return error_envelope(
                    "precondition_failed",
                    f"Payment link requires a tentative booking. Current booking flow step: '{flow.get('step')}'.",
                )

            actual_order_id = order_id or flow.get("pms_reservation_no") or flow.get("pms_reservation_id")
            if not actual_order_id:
                return error_envelope("validation_error", "Missing reservation order_id for payment link.")

            customer = customer_info
            if not customer and (shared.get("guest_name") or shared.get("guest_email")):
                name_parts = (shared.get("guest_name") or "Guest").split(" ", 1)
                customer = {
                    "firstname": name_parts[0],
                    "lastname": name_parts[1] if len(name_parts) > 1 else "",
                    "email": shared.get("guest_email") or "",
                    "phoneNumber": shared.get("guest_phone") or "",
                }

            from backend.service.payplus_payment_service import default_payplus_service
            amount = booking_summary.get("total_amount")
            currency = booking_summary.get("currency_code", "USD")

            payment_url = await default_payplus_service.create_payment_session(
                hotel_id=hotel_id,
                order_id=str(actual_order_id),
                amount=amount,
                currency=currency,
                redirect_url=redirect_url,
                customer_info=customer,
            )

            # Update booking flow to reflect payment pending
            await default_state_service.update_booking_flow(
                hotel_id=hotel_id,
                session_id=ctx.session_id,
                expected_version=doc.get("version", 1),
                updates={
                    "payment_status": "pending",
                },
                writer_name="payment",
            )

            # Spawn background payment tracking
            import asyncio
            from backend.service.payment_polling_service import default_payment_polling_service
            idempotency_key = flow.get("idempotency_key") or ""
            asyncio.create_task(
                default_payment_polling_service.poll_and_confirm(
                    hotel_id=hotel_id,
                    session_id=ctx.session_id,
                    order_id=str(actual_order_id),
                    idempotency_key=idempotency_key,
                )
            )

            return success_envelope(data={
                "payment_url": payment_url,
                "order_id": str(actual_order_id),
                "amount": str(amount),
                "currency": str(currency).upper(),
                "status": "pending",
            })
        except Exception as exc:
            return error_envelope("payment_link_failed", str(exc))

    return [
        ToolDefinition(
            name="create_payment_link",
            description=(
                "Generates a secure hosted PayPlus payment link for a confirmed booking. "
                "Inputs: booking_summary (dict), confirmation_token (str), order_id (str), redirect_url (optional str), customer_info (optional dict). "
                "Output: payment_url and order metadata."
            ),
            fn=create_payment_link,
        ),
    ]
