"""
PayPlus payment gateway service.
Handles HotelIPG gateway lookup, stripping internal secrets, and creating hosted PayPlus payment sessions.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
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

        try:
            payment_amount = Decimal(str(amount))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError("amount must be a valid amount.") from exc
        if not payment_amount.is_finite() or payment_amount <= 0:
            raise ValueError("amount must be greater than zero.")
        payment_amount = payment_amount.quantize(Decimal("0.01"))
        if payment_amount <= 0:
            raise ValueError("amount must be at least one cent.")
        if isinstance(hotel_id, bool) or not isinstance(hotel_id, int) or hotel_id <= 0:
            raise ValueError("hotel_id must be a positive integer.")
        if not isinstance(order_id, str) or not order_id.strip():
            raise ValueError("order_id is required.")
        if not isinstance(currency, str):
            raise ValueError("currency must be a three-letter currency code.")
        normalized_currency = currency.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", normalized_currency):
            raise ValueError("currency must be a three-letter currency code.")
        if not isinstance(redirect_url, str):
            raise ValueError("redirect_url must be a valid HTTPS URL.")
        redirect = urlparse(redirect_url.strip())
        if (
            redirect.scheme != "https"
            or not redirect.hostname
            or redirect.username is not None
            or redirect.password is not None
        ):
            raise ValueError("redirect_url must be a valid HTTPS URL.")

        payload: dict[str, Any] = {
            "hotelId": hotel_id,
            "currency": normalized_currency,
            "amount": float(payment_amount),
            "orderId": order_id.strip(),
            "description": description or f"Hotel reservation {order_id.strip()}",
            "redirectUrl": redirect_url.strip(),
        }
        if customer_info is not None and not isinstance(customer_info, dict):
            raise ValueError("customer_info must be an object.")
        if customer_info:
            forbidden = {"card", "card_number", "cvv", "cvc", "pin", "security_code"}
            normalized_keys = {str(key).casefold() for key in customer_info}
            if any(
                key in forbidden or any(field in key for field in forbidden)
                for key in normalized_keys
            ):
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

        if not isinstance(res, dict) or str(res.get("result") or "").strip().casefold() != "success":
            raise PayPlusPaymentError("PayPlus payment-session creation was unsuccessful.")
        details = res.get("data")
        payment_url = details.get("link") if isinstance(details, dict) else None
        payment_url = payment_url.strip() if isinstance(payment_url, str) else None
        parsed_url = urlparse(payment_url or "")

        if (
            not payment_url
            or parsed_url.scheme != "https"
            or not parsed_url.hostname
            or parsed_url.username is not None
            or parsed_url.password is not None
        ):
            raise PayPlusPaymentError(
                "PayPlus payment-session response did not include a valid checkout URL in data.link."
            )

        return payment_url


default_payplus_service = PayPlusPaymentService()
