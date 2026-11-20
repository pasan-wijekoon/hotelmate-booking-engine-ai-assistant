"""
PayPlus payment gateway service.
Handles HotelIPG gateway lookup, stripping internal secrets, and creating hosted PayPlus payment sessions.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

from backend.service.pms_client import PmsClient, PmsError


class PayPlusPaymentError(RuntimeError):
    """Raised when the PayPlus payment contract fails."""
    pass


class PayPlusPaymentService:
    def __init__(self, pms_client: PmsClient | None = None):
        self.pms = pms_client or PmsClient()

    async def get_active_payplus_ipg(self, hotel_id: int) -> dict[str, Any] | None:
        """
        Fetch IPG configuration from PMS and return the active PayPlus configuration.
        Strips internal secrets and sensitive fields before returning.
        """
        try:
            payload = await self.pms.get_json("/api/hotelipg", params={"hotelId": hotel_id})
        except PmsError as exc:
            raise PayPlusPaymentError(f"HotelMate PMS IPG lookup failed: {exc}") from exc

        items: list[dict[str, Any]] = []
        if isinstance(payload, list):
            items = [item for item in payload if isinstance(item, dict)]
        elif isinstance(payload, dict):
            for key in ("data", "result", "items", "hotelIPGs"):
                if isinstance(payload.get(key), list):
                    items = [item for item in payload[key] if isinstance(item, dict)]
                    break
            if not items:
                items = [payload]

        payplus = next(
            (
                item
                for item in items
                if str(item.get("ipgName") or "").strip().casefold() == "payplus"
                and item.get("isIPGActive", True)
            ),
            None,
        )

        if not payplus:
            return None

        # Sanitize and strip sensitive credentials
        sensitive_keys = {
            "secretkey", "apikey", "password", "merchantkey", "hashkey", "privatekey",
            "secret_key", "api_key", "terminal_password",
        }
        sanitized = {
            k: v
            for k, v in payplus.items()
            if str(k).casefold() not in sensitive_keys
        }
        return sanitized

    async def create_payment_session(
        self,
        hotel_id: int,
        order_id: str,
        amount: Decimal | float | int | str,
        currency: str,
        redirect_url: str,
        description: str | None = None,
        customer_info: dict[str, Any] | None = None,
    ) -> str:
        """
        Create a PayPlus payment session via PMS POST /api/payplus/payment-session.
        Returns the hosted payment URL.
        """
        # Verify active PayPlus gateway exists
        ipg = await self.get_active_payplus_ipg(hotel_id)
        if not ipg:
            raise PayPlusPaymentError("No active PayPlus payment gateway configured for this hotel.")

        payload: dict[str, Any] = {
            "hotelId": hotel_id,
            "currency": currency.strip().upper(),
            "amount": float(Decimal(str(amount)).quantize(Decimal("0.01"))),
            "orderId": order_id.strip(),
            "description": description or f"Hotel reservation {order_id.strip()}",
            "redirectUrl": redirect_url.strip(),
        }
        if customer_info:
            forbidden = {"card", "card_number", "cvv", "cvc", "pin", "security_code"}
            normalized_keys = {str(key).casefold() for key in customer_info}
            if forbidden.intersection(normalized_keys):
                raise ValueError("Payment-card data must never be supplied to the Payment service.")
            allowed = ("firstname", "lastname", "email", "phoneNumber", "dialCode")
            payload["customerInfo"] = {
                k: str(customer_info[k]).strip()
                for k in allowed
                if customer_info.get(k) is not None and str(customer_info[k]).strip()
            }

        try:
            res = await self.pms.post_json("/api/payplus/payment-session", json_data=payload)
        except PmsError as exc:
            raise PayPlusPaymentError(f"PayPlus payment-session creation failed: {exc}") from exc

        details = res.get("data") if isinstance(res, dict) else None
        payment_url = details.get("link") if isinstance(details, dict) else None
        payment_url = payment_url.strip() if isinstance(payment_url, str) else None
        parsed_url = urlparse(payment_url or "")

        if (
            not payment_url
            or parsed_url.scheme not in ("http", "https")
            or not parsed_url.netloc
        ):
            raise PayPlusPaymentError(
                "PayPlus payment-session response did not include a valid checkout URL in data.link."
            )

        return payment_url


default_payplus_service = PayPlusPaymentService()
