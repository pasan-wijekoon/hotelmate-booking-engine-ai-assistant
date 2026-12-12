"""Write-class default nano helpers (11, 12, 15, 16, 18, 19; 13 is retired)."""

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from backend.gateway import (
    GatewayUnavailable,
    Helper,
    Permit,
    WriteTarget,
)
from backend.helpers.client import PmsHelperClient
from backend.helpers.models import HelperError, HelperResult, PaymentReturnEvent


# -- Helper 11: Create reservation (Tentative) -------------------------------


async def create_reservation(
    client: PmsHelperClient,
    caller_id: str,
    *,
    order_reference: str,
    booking_payload: Mapping[str, Any] | None = None,
) -> HelperResult[dict[str, Any]]:
    """Helper 11: POST /api/reservation/booking-feed via ActionGate (D-70, D-115)."""
    client.status_codes.require_booking_ready()
    target = WriteTarget(order_reference=order_reference)

    async def _call(permit: Permit) -> HelperResult[dict[str, Any]]:
        payload = dict(booking_payload or {})
        payload["data"] = {**dict(payload.get("data") or {}), **permit.arguments}
        try:
            resp = await client.send(
                Helper.CREATE_RESERVATION,
                "POST",
                "/api/reservation/booking-feed",
                json_body=payload,
                inject_body=("hotelId",),
            )
        except HelperError:
            raise
        except GatewayUnavailable as exc:
            if exc.maybe_sent:
                # D-52: Check by orderReference before releasing claim or retrying.
                check_resp = await client.send(
                    Helper.CREATE_RESERVATION,
                    "GET",
                    "/api/reservation",
                    params={"searchTerm": order_reference},
                    inject_query=("hotelId",),
                    retry_safe=True,
                )
                existing = check_resp.json()
                if isinstance(existing, list) and existing:
                    return HelperResult(
                        data=dict(existing[0]),
                        source="pms:/api/reservation",
                        fetched_at=check_resp.fetched_at,
                        trace_id=check_resp.trace_id,
                    )
                await client.gate.release(permit)
            raise
        body = resp.json()
        return HelperResult(
            data=dict(body) if isinstance(body, Mapping) else {"result": body},
            source="pms:/api/reservation/booking-feed",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(
        caller_id, Helper.CREATE_RESERVATION, _call, target=target
    )


# -- Helper 12: Create payment session ---------------------------------------


async def create_payment_session(
    client: PmsHelperClient,
    caller_id: str,
    *,
    order_reference: str,
    description: str = "HotelMate Reservation Payment",
) -> HelperResult[dict[str, Any]]:
    """Helper 12: POST /api/payplus/payment-session via ActionGate (D-146)."""
    target = WriteTarget(order_reference=order_reference)

    async def _call(permit: Permit) -> HelperResult[dict[str, Any]]:
        args = permit.arguments
        body = {
            "currency": args["currency"],
            "amount": float(args["amount"]),
            "orderId": str(args["orderId"]),
            "description": description,
            "redirectUrl": args["redirectUrl"],
            "customerInfo": dict(args["customerInfo"]),
        }
        resp = await client.send(
            Helper.CREATE_PAYMENT_SESSION,
            "POST",
            "/api/payplus/payment-session",
            json_body=body,
            inject_body=("hotelId",),
        )
        data = resp.json()
        return HelperResult(
            data=dict(data) if isinstance(data, Mapping) else {"result": data},
            source="pms:/api/payplus/payment-session",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(
        caller_id, Helper.CREATE_PAYMENT_SESSION, _call, target=target
    )


# -- Helper 15: Send email ---------------------------------------------------


async def send_email(
    client: PmsHelperClient,
    caller_id: str,
    *,
    target: WriteTarget,
    subject: str,
    body: str,
    is_html: bool = True,
    sender_name: str | None = None,
) -> HelperResult[dict[str, Any]]:
    """Helper 15: POST /api/email/send via ActionGate."""

    async def _call(permit: Permit) -> HelperResult[dict[str, Any]]:
        payload: dict[str, Any] = {
            "toEmail": permit.arguments["recipient"],
            "subject": subject,
            "body": body,
            "isHtml": is_html,
        }
        if sender_name:
            payload["senderName"] = sender_name
        resp = await client.send(
            Helper.SEND_EMAIL,
            "POST",
            "/api/email/send",
            json_body=payload,
        )
        data = resp.json() if resp.content else {"sent": True}
        return HelperResult(
            data=dict(data) if isinstance(data, Mapping) else {"result": data},
            source="pms:/api/email/send",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(caller_id, Helper.SEND_EMAIL, _call, target=target)


# -- Helper 16: Process payment return (callback/event handler) --------------


async def process_payment_return(
    client: PmsHelperClient,
    *,
    order_reference: str,
    reservation_id: int,
    idempotency_key: str,
    raw_event: Mapping[str, Any],
) -> HelperResult[PaymentReturnEvent]:
    """Helper 16: Backend payment return handler (never trusts browser success, D-141, O-54)."""
    ctx = client.session()
    dedupe_key = (ctx.hotel_id, ctx.session_id, idempotency_key)
    is_duplicate = dedupe_key in client._seen_payment_returns
    client._seen_payment_returns.add(dedupe_key)

    event = PaymentReturnEvent(
        session_id=ctx.session_id,
        order_reference=order_reference,
        reservation_id=reservation_id,
        idempotency_key=idempotency_key,
        raw_event={**dict(raw_event), "duplicate": is_duplicate},
        verified=False,
    )
    return HelperResult(
        data=event,
        source="callback:payment_return",
        fetched_at=datetime.now(tz=UTC),
        trace_id=ctx.trace_id,
    )


# -- Helper 18: Set reservation status (Paid) --------------------------------


async def set_reservation_paid(
    client: PmsHelperClient,
    caller_id: str,
    *,
    order_reference: str,
) -> HelperResult[dict[str, Any]]:
    """Helper 18: PATCH /api/reservation/{reservationId}/status -> Paid + read-after-write (O-56)."""
    _, paid_name = client.status_codes.require_status("Paid")
    target = WriteTarget(order_reference=order_reference)

    async def _call(permit: Permit) -> HelperResult[dict[str, Any]]:
        reservation_id = int(permit.arguments["reservationId"])
        resp = await client.send(
            Helper.SET_RESERVATION_PAID,
            "PATCH",
            "/api/reservation/{reservationId}/status",
            path_params={"reservationId": reservation_id},
            json_body=paid_name,
        )
        # O-56: Read-after-write verification.
        verify_resp = await client.send(
            Helper.SET_RESERVATION_PAID,
            "GET",
            "/api/reservation/{id}",
            path_params={"id": reservation_id},
            retry_safe=True,
        )
        verified = verify_resp.json()
        return HelperResult(
            data=dict(verified) if isinstance(verified, Mapping) else {"status": paid_name},
            source="pms:/api/reservation/{reservationId}/status",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(
        caller_id, Helper.SET_RESERVATION_PAID, _call, target=target
    )


# -- Helper 19: Post charge (upsell) -----------------------------------------


async def post_charge(
    client: PmsHelperClient,
    caller_id: str,
    *,
    order_reference: str,
    package_id: str,
    conversion_rate: float = 1.0,
) -> HelperResult[dict[str, Any]]:
    """Helper 19: POST /api/reservation/post-charges via ActionGate (D-122, D-123, D-124)."""
    target = WriteTarget(order_reference=order_reference, package_id=package_id)

    async def _call(permit: Permit) -> HelperResult[dict[str, Any]]:
        args = permit.arguments
        body = {
            "reservationDetailId": args["reservationDetailId"],
            "reservationMasterId": args["reservationMasterId"],
            "nameId": args["nameId"],
            "hotelCode": args["hotelCode"],
            "accountId": args["accountId"],
            "amount": float(args["amount"]),
            "tranDate": datetime.now(tz=UTC).isoformat(),
            "currencyCode": args["currency"],
            "conversionRate": conversion_rate,
            "remarks": args["remarks"],
            "tranTypeId": 1,
            "isTaxApplied": False,
            "ssclTaxAmount": 0,
            "vatTaxAmount": 0,
            "serviceChargeAmount": 0,
            "tdlTaxAmount": 0,
            "ssclTaxId": 0,
            "vatTaxId": 0,
            "serviceChargeId": 0,
            "tdlTaxId": 0,
            "createdBy": "IBE",
        }
        resp = await client.send(
            Helper.POST_CHARGE,
            "POST",
            "/api/reservation/post-charges",
            json_body=body,
        )
        data = resp.json() if resp.content else {"posted": True}
        return HelperResult(
            data=dict(data) if isinstance(data, Mapping) else {"result": data},
            source="pms:/api/reservation/post-charges",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(caller_id, Helper.POST_CHARGE, _call, target=target)
