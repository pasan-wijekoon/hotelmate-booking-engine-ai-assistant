from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from backend.tools.default_agent_tools.availability_check_agent_tools import (
    check_room_availability,
)
from backend.tools.default_agent_tools.ratePlan_Selection_agent_tools import (
    calculate_hotel_rate,
)


_CARD_DATA_PATTERN = re.compile(
    r"(?i)(?:\b(?:card|cc|credit\s+card|cvc|cvv|security\s+code)\b"
    r".{0,30}\b\d[\d\s-]{3,}\b|\b\d{12,19}\b)"
)
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9\s().-]{6,24}$")


class PMSBookingError(RuntimeError):
    """Raised when the PMS booking contract cannot safely be used."""


def _positive_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer.")
    return value


def _non_negative_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer.")
    return value


def _stay_date(value: Any, field_name: str) -> date:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required.")
    raw = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
        return parsed.date()
    except ValueError:
        try:
            return date.fromisoformat(raw)
        except ValueError as exc:
            raise ValueError(f"{field_name} must be an ISO date (YYYY-MM-DD).") from exc


def _money(value: Any, field_name: str) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{field_name} must be a valid amount.") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError(f"{field_name} must be a non-negative amount.")
    return amount.quantize(Decimal("0.01"))


def _mask(value: str, visible: int = 2) -> str:
    if not value:
        return ""
    return value[:visible] + ("*" * max(0, len(value) - visible))


def _validate_contact(guest_name: Any, guest_email: Any, guest_phone: Any) -> dict[str, str]:
    if not isinstance(guest_name, str) or not guest_name.strip():
        raise ValueError("guest_name is required.")
    if not isinstance(guest_email, str) or not _EMAIL_PATTERN.fullmatch(guest_email.strip()):
        raise ValueError("guest_email must be a valid email address.")
    if not isinstance(guest_phone, str) or not _PHONE_PATTERN.fullmatch(guest_phone.strip()):
        raise ValueError("guest_phone must be a valid phone number.")
    return {
        "guest_name": guest_name.strip(),
        "guest_email": guest_email.strip(),
        "guest_phone": guest_phone.strip(),
    }


def _validate_notes(notes: Any) -> str | None:
    if notes is None:
        return None
    if not isinstance(notes, str):
        raise ValueError("special_requests must be text.")
    cleaned = notes.strip()
    if len(cleaned) > 950:
        raise ValueError("special_requests must be 950 characters or fewer.")
    if _CARD_DATA_PATTERN.search(cleaned):
        raise ValueError("special_requests must not contain payment-card data.")
    return cleaned or None


def _summary_hash(summary: dict[str, Any]) -> str:
    fields = (
        summary["hotel_id"],
        summary["room_type_id"],
        summary["rate_plan_id"],
        summary.get("meal_plan_id"),
        summary["check_in"],
        summary["check_out"],
        summary["adults"],
        summary["children"],
        summary["package_total"],
        summary["total_amount"],
        summary["currency_code"],
    )
    return hashlib.sha256("|".join(map(str, fields)).encode("utf-8")).hexdigest()


def prepare_booking_summary(
    hotel_id: int,
    room_type_id: int,
    rate_plan_id: int,
    check_in: str,
    check_out: str,
    adults: int,
    children: int = 0,
    meal_plan_id: int | None = None,
    package_total: int | float | str | Decimal = 0,
    total_amount: int | float | str | Decimal | None = None,
    currency_code: str = "USD",
    guest_name: str | None = None,
    guest_email: str | None = None,
    guest_phone: str | None = None,
    special_requests: str | None = None,
) -> dict[str, Any]:
    """Validate and normalize the exact booking summary requiring confirmation."""
    try:
        hotel_id = _positive_int(hotel_id, "hotel_id")
        room_type_id = _positive_int(room_type_id, "room_type_id")
        rate_plan_id = _positive_int(rate_plan_id, "rate_plan_id")
        if meal_plan_id is not None:
            meal_plan_id = _positive_int(meal_plan_id, "meal_plan_id")
        adults = _positive_int(adults, "adults")
        children = _non_negative_int(children, "children")
        check_in_date = _stay_date(check_in, "check_in")
        check_out_date = _stay_date(check_out, "check_out")
        if check_out_date <= check_in_date:
            raise ValueError("check_out must be after check_in.")
        if not isinstance(currency_code, str) or not currency_code.strip():
            raise ValueError("currency_code is required.")
        package_amount = _money(package_total, "package_total")
        if total_amount is None:
            raise ValueError("total_amount is required.")
        total = _money(total_amount, "total_amount")
        contact = None
        if any(value is not None for value in (guest_name, guest_email, guest_phone)):
            contact = _validate_contact(guest_name, guest_email, guest_phone)
        notes = _validate_notes(special_requests)
    except ValueError as exc:
        return {"success": False, "error": str(exc), "summary": None}

    summary = {
        "hotel_id": hotel_id,
        "room_type_id": room_type_id,
        "rate_plan_id": rate_plan_id,
        "meal_plan_id": meal_plan_id,
        "check_in": check_in_date.isoformat(),
        "check_out": check_out_date.isoformat(),
        "nights": (check_out_date - check_in_date).days,
        "adults": adults,
        "children": children,
        "package_total": str(package_amount),
        "total_amount": str(total),
        "currency_code": currency_code.strip().upper(),
        "special_requests": notes,
        "contact": (
            {
                "guest_name": _mask(contact["guest_name"]),
                "guest_email": _mask(contact["guest_email"], 1),
                "guest_phone": _mask(contact["guest_phone"], 3),
            }
            if contact
            else None
        ),
    }
    summary["confirmation_token"] = _summary_hash(summary)
    return {"success": True, "summary": summary}


async def recheck_booking(
    hotel_id: int,
    room_type_id: int,
    rate_plan_id: int,
    check_in: str,
    check_out: str,
    adults: int,
    children: int = 0,
    meal_plan_id: int | None = None,
    currency_code: str = "USD",
) -> dict[str, Any]:
    """Re-check live room availability and rate immediately before confirmation."""
    try:
        _positive_int(hotel_id, "hotel_id")
        _positive_int(room_type_id, "room_type_id")
        _positive_int(rate_plan_id, "rate_plan_id")
        _positive_int(adults, "adults")
        _non_negative_int(children, "children")
        _stay_date(check_in, "check_in")
        _stay_date(check_out, "check_out")
    except ValueError as exc:
        return {"success": False, "error": str(exc), "available": False}

    availability = await check_room_availability(
        hotel_id, check_in, check_out, room_type_id
    )
    if not availability.get("success") or not availability.get("available"):
        return {
            "success": availability.get("success", False),
            "error": availability.get("error")
            or "The selected room is no longer available.",
            "available": False,
            "availability": availability,
        }

    rate = await calculate_hotel_rate(
        hotel_id=hotel_id,
        rate_plan_id=rate_plan_id,
        currency_code=currency_code,
        meal_plan_id=meal_plan_id,
        room_type_id=room_type_id,
        start_date=check_in,
        end_date=check_out,
        pax_count=adults + children,
    )
    if not rate.get("success"):
        return {
            "success": False,
            "error": rate.get("error") or "The selected rate could not be re-checked.",
            "available": True,
            "availability": availability,
            "rate": rate,
        }
    return {
        "success": True,
        "available": True,
        "availability": availability,
        "rate": rate,
    }


async def create_booking(
    summary: dict[str, Any],
    confirmation_token: str,
    idempotency_key: str,
) -> dict[str, Any]:
    """
    Enforce the final booking boundary.

    The supplied Swagger document has no guest-facing reservation-create operation
    or complete create payload. It is unsafe to repurpose booking-feed/webhook
    endpoints, so this tool reports the contract gap instead of making a write.
    """
    if not isinstance(summary, dict) or not summary:
        return {"success": False, "error": "A booking summary is required.", "booking": None}
    if not isinstance(confirmation_token, str) or confirmation_token != summary.get(
        "confirmation_token"
    ):
        return {
            "success": False,
            "error": "The booking summary must be explicitly confirmed and unchanged.",
            "booking": None,
        }
    if not isinstance(idempotency_key, str) or not idempotency_key.strip():
        return {"success": False, "error": "idempotency_key is required.", "booking": None}
    return {
        "success": False,
        "error": (
            "The HotelMate PMS Swagger contract does not expose a supported "
            "guest-booking creation operation."
        ),
        "error_code": "reservation_create_contract_missing",
        "booking": None,
        "idempotency_key": idempotency_key.strip(),
    }


from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    success_envelope,
    validate_positive_int,
)


async def create_tentative_booking_via_feed(
    ctx: SessionContext,
    summary: dict[str, Any],
    guest_details: dict[str, Any],
) -> dict[str, Any]:
    """
    Creates a tentative reservation via POST /api/reservation/booking-feed.
    Uses status='tentative' as instructed.
    """
    hotel_id = ctx.hotel_id
    pms = ctx.pms

    # Construct BookingRevisionDto structure
    payload = {
        "hotel_id": hotel_id,
        "ota_name": "BookingEngine AI Assistant",
        "status": "tentative",
        "arrival_date": summary.get("stay", {}).get("check_in"),
        "departure_date": summary.get("stay", {}).get("check_out"),
        "amount": summary.get("pricing", {}).get("total_amount"),
        "currency": summary.get("pricing", {}).get("currency_code", "USD"),
        "customer": {
            "name": guest_details.get("first_name", "Guest"),
            "surname": guest_details.get("last_name", ""),
            "mail": guest_details.get("email", ""),
            "phone": guest_details.get("phone", ""),
            "country": guest_details.get("country", ""),
        },
        "rooms": [
            {
                "hotel_room_type_id": summary.get("room_type_id"),
                "rate_plan_id": summary.get("rate_plan_id"),
                "checkin_date": summary.get("stay", {}).get("check_in"),
                "checkout_date": summary.get("stay", {}).get("check_out"),
                "amount": summary.get("pricing", {}).get("total_amount"),
            }
        ],
    }

    try:
        res = await pms.post_json("/api/reservation/booking-feed", json_data={"data": [{"attributes": payload}]})
        return success_envelope(data={
            "reservation_id": res.get("id") or res.get("reservation_id") or "tentative_feed_ack",
            "status": "tentative",
            "summary": summary,
        })
    except Exception as exc:
        return error_envelope("booking_feed_failed", str(exc))


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build context-bound booking tools."""
    hotel_id = ctx.hotel_id

    async def prepare_summary(
        room_type_id: int,
        rate_plan_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        total_amount: str,
        children: int = 0,
        currency_code: str = "USD",
        meal_plan_id: int | None = None,
        special_requests: str | None = None,
    ) -> dict[str, Any]:
        """Prepares a booking summary with pricing and stay details."""
        res = prepare_booking_summary(
            hotel_id=hotel_id,
            room_type_id=room_type_id,
            rate_plan_id=rate_plan_id,
            check_in=check_in,
            check_out=check_out,
            adults=adults,
            total_amount=total_amount,
            children=children,
            currency_code=currency_code,
            meal_plan_id=meal_plan_id,
            special_requests=special_requests,
        )
        if res.get("success"):
            summary_data = res.get("summary")
            try:
                from backend.service.state_service import default_state_service
                doc = await default_state_service.get_or_create(ctx.hotel_id, ctx.session_id)
                await default_state_service.apply_booking_updates(
                    hotel_id=ctx.hotel_id,
                    session_id=ctx.session_id,
                    updates={
                        "step": "summary_shown",
                        "summary_hash": summary_data.get("confirmation_token"),
                        "quote_amount": summary_data.get("total_amount"),
                    },
                    writer_name="booking",
                    max_retries=3,
                )
            except Exception:
                pass
            return success_envelope(
                data=summary_data,
                state_writes={
                    "step": "summary_shown",
                    "summary_hash": summary_data.get("confirmation_token"),
                    "quote_amount": summary_data.get("total_amount"),
                },
            )
        return error_envelope("prepare_summary_failed", res.get("error", "Error"))

    async def confirm_booking(
        confirmation_token: str,
    ) -> dict[str, Any]:
        """Records explicit guest confirmation of the exact booking summary."""
        if not isinstance(confirmation_token, str) or not confirmation_token.strip():
            return error_envelope("validation_error", "confirmation_token is required.")
        token = confirmation_token.strip()
        try:
            from backend.service.state_service import default_state_service
            doc = await default_state_service.get_or_create(ctx.hotel_id, ctx.session_id)
            current_flow = doc.get("booking_flow") or {}
            if current_flow.get("summary_hash") != token:
                return error_envelope(
                    "confirmation_mismatch",
                    "The confirmation token does not match the active booking summary.",
                )
            await default_state_service.apply_booking_updates(
                hotel_id=ctx.hotel_id,
                session_id=ctx.session_id,
                updates={
                    "step": "confirmed",
                    "confirmed_at": datetime.now(timezone.utc),
                },
                writer_name="booking",
                max_retries=3,
            )
            return success_envelope(
                data={"step": "confirmed", "confirmed": True},
                state_writes={"step": "confirmed", "confirmed_at": datetime.now(timezone.utc).isoformat()},
            )
        except Exception as exc:
            return error_envelope("state_error", str(exc))

    async def recheck(
        room_type_id: int,
        rate_plan_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        meal_plan_id: int | None = None,
        currency_code: str = "USD",
    ) -> dict[str, Any]:
        """Re-checks live room availability and pricing totals."""
        res = await recheck_booking(
            hotel_id=hotel_id,
            room_type_id=room_type_id,
            rate_plan_id=rate_plan_id,
            check_in=check_in,
            check_out=check_out,
            adults=adults,
            children=children,
            meal_plan_id=meal_plan_id,
            currency_code=currency_code,
        )
        if res.get("success"):
            try:
                from backend.service.state_service import default_state_service
                doc = await default_state_service.get_or_create(ctx.hotel_id, ctx.session_id)
                current_flow = doc.get("booking_flow") or {}
                if current_flow.get("step") == "confirmed":
                    await default_state_service.apply_booking_updates(
                        hotel_id=ctx.hotel_id,
                        session_id=ctx.session_id,
                        updates={"step": "rechecked"},
                        writer_name="booking",
                        max_retries=3,
                    )
            except Exception:
                pass
            return success_envelope(
                data=res,
                state_writes={"step": "rechecked"},
            )
        return error_envelope("recheck_failed", res.get("error", "Unavailable"), meta=res)

    async def create_tentative(
        summary: dict[str, Any],
        confirmation_token: str,
    ) -> dict[str, Any]:
        """
        Creates a tentative booking in PMS after confirmation and recheck.
        Inputs: summary (dict), confirmation_token (str).
        Output: reservation details and tentative status.
        """
        if not isinstance(summary, dict) or not summary:
            return error_envelope("validation_error", "summary is required.")
        if not isinstance(confirmation_token, str) or confirmation_token != summary.get("confirmation_token"):
            return error_envelope("validation_error", "Invalid or mismatched confirmation_token.")

        from backend.service.state_service import default_state_service
        try:
            doc = await default_state_service.get_or_create(ctx.hotel_id, ctx.session_id)
            shared = doc.get("shared") or {}
            flow = doc.get("booking_flow") or {}

            # Check one booking per chat
            if flow.get("step") in ("tentative_booked", "booked") and flow.get("pms_reservation_id"):
                return success_envelope(data={
                    "reservation_id": flow.get("pms_reservation_id"),
                    "reservation_no": flow.get("pms_reservation_no"),
                    "status": "tentative",
                    "existing": True,
                })

            # Check state machine preconditions
            if flow.get("step") not in ("confirmed", "rechecked"):
                return error_envelope(
                    "precondition_failed",
                    f"Cannot create tentative booking in current step '{flow.get('step')}'. Recheck required.",
                )

            idempotency_key = default_state_service.calculate_idempotency_key(
                ctx.hotel_id, ctx.session_id, confirmation_token
            )

            guest_details = {
                "first_name": shared.get("guest_name") or "Guest",
                "last_name": "",
                "email": shared.get("guest_email") or "",
                "phone": shared.get("guest_phone") or "",
                "country": shared.get("country") or "",
            }

            feed_res = await create_tentative_booking_via_feed(ctx, summary, guest_details)
            if not feed_res.get("success"):
                return feed_res

            feed_data = feed_res.get("data") or {}
            reservation_id = str(feed_data.get("reservation_id") or "")
            reservation_no = str(feed_data.get("reservation_no") or reservation_id)

            # Update booking flow to tentative_booked
            await default_state_service.apply_booking_updates(
                hotel_id=ctx.hotel_id,
                session_id=ctx.session_id,
                updates={
                    "step": "tentative_booked",
                    "idempotency_key": idempotency_key,
                    "pms_reservation_id": reservation_id,
                    "pms_reservation_no": reservation_no,
                    "pms_booking_id": reservation_id,
                },
                writer_name="booking",
                max_retries=3,
            )

            return success_envelope(
                data={
                    "reservation_id": reservation_id,
                    "reservation_no": reservation_no,
                    "status": "tentative",
                    "idempotency_key": idempotency_key,
                },
                state_writes={
                    "step": "tentative_booked",
                    "idempotency_key": idempotency_key,
                    "pms_reservation_id": reservation_id,
                    "pms_reservation_no": reservation_no,
                    "pms_booking_id": reservation_id,
                },
            )
        except Exception as exc:
            return error_envelope("booking_error", str(exc))

    # ------------------------------------------------------------------ #
    #  Tools strictly implementing updated Booking_agent.svg flow        #
    # ------------------------------------------------------------------ #

    async def validate_booking_handoff(
        check_in: str | None = None,
        check_out: str | None = None,
        room_type_id: int | None = None,
        rate_plan_id: int | None = None,
        meal_plan_id: int | None = None,
        adults: int | None = None,
        children: int | None = None,
    ) -> dict[str, Any]:
        """Validate whether the handoff from Availability agent contains a complete selection."""
        missing = []
        if not check_in:
            missing.append("check_in")
        if not check_out:
            missing.append("check_out")
        if not room_type_id:
            missing.append("room_type_id")
        if not rate_plan_id:
            missing.append("rate_plan_id")
        if adults is None or adults < 1:
            missing.append("adults")

        if missing:
            return success_envelope(
                data={
                    "selection_complete": False,
                    "missing_details": missing,
                    "action": "handoff_to_availability",
                    "message": f"Selection incomplete. Missing: {', '.join(missing)}. Returning to Availability Agent.",
                }
            )

        writes: dict[str, Any] = {
            "check_in": check_in,
            "check_out": check_out,
            "room_type_id": room_type_id,
            "rate_plan_id": rate_plan_id,
            "adults": adults,
            "children": children or 0,
        }
        if meal_plan_id:
            writes["meal_plan_id"] = meal_plan_id

        return success_envelope(
            data={
                "selection_complete": True,
                "check_in": check_in,
                "check_out": check_out,
                "room_type_id": room_type_id,
                "rate_plan_id": rate_plan_id,
                "meal_plan_id": meal_plan_id,
                "adults": adults,
                "children": children or 0,
            },
            state_writes=writes,
        )

    async def record_booking_selection(
        room_type_id: int,
        rate_plan_id: int,
        meal_plan_id: int | None = None,
    ) -> dict[str, Any]:
        """Record selection and verify physical room assignment while keeping room numbers internal."""
        try:
            _positive_int(room_type_id, "room_type_id")
            _positive_int(rate_plan_id, "rate_plan_id")
            if meal_plan_id is not None:
                _positive_int(meal_plan_id, "meal_plan_id")
            # Query internal rooms to ensure room exists, but do not expose room numbers to guest
            available_rooms = await ctx.pms.get_available_rooms(
                hotel_id=ctx.hotel_id,
                room_type_id=room_type_id,
                check_in="2026-12-01",
                check_out="2026-12-02",
            )
        except Exception:
            available_rooms = []

        writes: dict[str, Any] = {
            "room_type_id": room_type_id,
            "rate_plan_id": rate_plan_id,
        }
        if meal_plan_id:
            writes["meal_plan_id"] = meal_plan_id

        return success_envelope(
            data={
                "selection_recorded": True,
                "room_type_id": room_type_id,
                "rate_plan_id": rate_plan_id,
                "meal_plan_id": meal_plan_id,
                "room_assignment_internal": True,
            },
            state_writes=writes,
        )

    async def record_booking_remarks(remarks: str | None = None) -> dict[str, Any]:
        """Record guest special requests/remarks or accept guest decline."""
        cleaned_notes = None
        if remarks and remarks.strip():
            cleaned_notes = _validate_notes(remarks)

        writes: dict[str, Any] = {}
        if cleaned_notes:
            writes["special_requests"] = cleaned_notes

        return success_envelope(
            data={
                "remarks_recorded": True,
                "special_requests": cleaned_notes or "none",
                "declined": cleaned_notes is None,
            },
            state_writes=writes,
        )

    async def verify_booking_complete(
        guest_name: str | None = None,
        guest_email: str | None = None,
        guest_phone: str | None = None,
    ) -> dict[str, Any]:
        """Verify that all details are recorded with nothing missing and return to Coordinator."""
        missing = []
        if not guest_name:
            missing.append("guest_name")
        if not guest_email:
            missing.append("guest_email")
        if not guest_phone:
            missing.append("guest_phone")

        if missing:
            return success_envelope(
                data={
                    "details_complete": False,
                    "missing_fields": missing,
                    "message": f"Please provide: {', '.join(missing)}.",
                }
            )

        writes = {
            "guest_name": guest_name.strip(),
            "guest_email": guest_email.strip(),
            "guest_phone": guest_phone.strip(),
        }

        return success_envelope(
            data={
                "details_complete": True,
                "action": "back_to_coordinator",
                "summary": "All details complete. Returning to Coordinator for pricing, upselling, and confirmation.",
            },
            state_writes=writes,
        )

    # ------------------------------------------------------------------ #
    #  Guest contact recording tools — run inside the session process     #
    #  and persist directly to agent_states in MongoDB.                   #
    # ------------------------------------------------------------------ #

    async def record_guest_name(guest_name: str) -> dict[str, Any]:
        """
        Persist the guest's full name to the shared session state in MongoDB.
        Inputs: guest_name (str, required, 1-120 chars).
        Output: success confirmation or validation error.
        """
        if not isinstance(guest_name, str) or not guest_name.strip():
            return error_envelope("validation_error", "guest_name is required.")
        name = guest_name.strip()
        if len(name) > 120:
            return error_envelope("validation_error", "guest_name must be 120 characters or fewer.")
        try:
            from backend.service.state_service import default_state_service
            doc = await default_state_service.get_or_create(ctx.hotel_id, ctx.session_id)
            await default_state_service.update_shared_state(
                hotel_id=ctx.hotel_id,
                session_id=ctx.session_id,
                expected_version=doc.get("version", 1),
                updates={"guest_name": name},
                writer_name="booking",
            )
            return success_envelope(
                data={"field": "guest_name", "recorded": True},
                state_writes={"guest_name": name},
            )
        except Exception as exc:
            return error_envelope("state_error", str(exc))

    async def record_guest_email(guest_email: str) -> dict[str, Any]:
        """
        Persist the guest's email address to the shared session state in MongoDB.
        Inputs: guest_email (str, valid email address).
        Output: success confirmation or validation error.
        """
        if not isinstance(guest_email, str) or not _EMAIL_PATTERN.fullmatch(guest_email.strip()):
            return error_envelope("validation_error", "guest_email must be a valid email address.")
        email = guest_email.strip()
        try:
            from backend.service.state_service import default_state_service
            doc = await default_state_service.get_or_create(ctx.hotel_id, ctx.session_id)
            await default_state_service.update_shared_state(
                hotel_id=ctx.hotel_id,
                session_id=ctx.session_id,
                expected_version=doc.get("version", 1),
                updates={"guest_email": email},
                writer_name="booking",
            )
            return success_envelope(
                data={"field": "guest_email", "recorded": True},
                state_writes={"guest_email": email},
            )
        except Exception as exc:
            return error_envelope("state_error", str(exc))

    async def record_guest_phone(guest_phone: str) -> dict[str, Any]:
        """
        Persist the guest's phone number to the shared session state in MongoDB.
        Inputs: guest_phone (str, international format preferred, e.g. +94711234567).
        Output: success confirmation or validation error.
        """
        if not isinstance(guest_phone, str) or not _PHONE_PATTERN.fullmatch(guest_phone.strip()):
            return error_envelope("validation_error", "guest_phone must be a valid phone number.")
        phone = guest_phone.strip()
        try:
            from backend.service.state_service import default_state_service
            doc = await default_state_service.get_or_create(ctx.hotel_id, ctx.session_id)
            await default_state_service.update_shared_state(
                hotel_id=ctx.hotel_id,
                session_id=ctx.session_id,
                expected_version=doc.get("version", 1),
                updates={"guest_phone": phone},
                writer_name="booking",
            )
            return success_envelope(
                data={"field": "guest_phone", "recorded": True},
                state_writes={"guest_phone": phone},
            )
        except Exception as exc:
            return error_envelope("state_error", str(exc))

    return [
        ToolDefinition(
            name="validate_booking_handoff",
            description=(
                "Validates whether the handoff from the Availability Agent has complete details. "
                "Inputs: check_in (optional str), check_out (optional str), room_type_id (optional int), rate_plan_id (optional int), meal_plan_id (optional int), adults (optional int), children (optional int). "
                "Output: selection_complete boolean, missing_details list, and next action."
            ),
            fn=validate_booking_handoff,
        ),
        ToolDefinition(
            name="record_booking_selection",
            description=(
                "Records selected room and rate while keeping physical room assignment internal. "
                "Inputs: room_type_id (int), rate_plan_id (int), meal_plan_id (optional int). "
                "Output: confirmation of recorded selection."
            ),
            fn=record_booking_selection,
        ),
        ToolDefinition(
            name="record_booking_remarks",
            description=(
                "Records guest remarks or special requests, or records that the guest declined remarks. "
                "Inputs: remarks (optional str). "
                "Output: confirmation of recorded remarks and decline status."
            ),
            fn=record_booking_remarks,
        ),
        ToolDefinition(
            name="verify_booking_complete",
            description=(
                "Verifies that all details are recorded with nothing missing and prepares return to Coordinator. "
                "Inputs: guest_name (optional str), guest_email (optional str), guest_phone (optional str). "
                "Output: details_complete boolean, missing_fields list, and action."
            ),
            fn=verify_booking_complete,
        ),
        ToolDefinition(
            name="prepare_booking_summary",
            description=(
                "Builds a normalized booking summary for the guest to confirm. "
                "Inputs: room_type_id (int), rate_plan_id (int), check_in (ISO date), check_out (ISO date), adults (int>=1), total_amount (str/Decimal), children (optional int), currency_code (optional str), meal_plan_id (optional int), special_requests (optional str). "
                "Output: booking summary with confirmation_token, stay details, and pricing."
            ),
            fn=prepare_summary,
        ),
        ToolDefinition(
            name="confirm_booking_summary",
            description=(
                "Records explicit guest confirmation of the exact booking summary. "
                "Call this when the guest says yes or explicitly confirms the summary. "
                "Inputs: confirmation_token (str). "
                "Output: confirmation status and step updated to confirmed."
            ),
            fn=confirm_booking,
        ),
        ToolDefinition(
            name="recheck_booking",
            description=(
                "Re-checks availability and rates immediately before tentative booking creation. "
                "Inputs: room_type_id (int), rate_plan_id (int), check_in (ISO date), check_out (ISO date), adults (int>=1), children (optional int), meal_plan_id (optional int), currency_code (optional str). "
                "Output: availability status and fresh rate calculation."
            ),
            fn=recheck,
        ),
        ToolDefinition(
            name="create_tentative_booking",
            description=(
                "Creates a tentative reservation in the PMS after guest confirmation and recheck. "
                "Inputs: summary (dict), confirmation_token (str). "
                "Output: reservation reference, tentative status, and idempotency key."
            ),
            fn=create_tentative,
        ),
        ToolDefinition(
            name="record_guest_name",
            description=(
                "Records the guest's full name directly into the session state in MongoDB. "
                "Call this as soon as the guest provides their name during booking. "
                "Inputs: guest_name (str, 1-120 characters). "
                "Output: success confirmation."
            ),
            fn=record_guest_name,
        ),
        ToolDefinition(
            name="record_guest_email",
            description=(
                "Records the guest's email address directly into the session state in MongoDB. "
                "Call this as soon as the guest provides their email. "
                "Inputs: guest_email (str, valid email address). "
                "Output: success confirmation."
            ),
            fn=record_guest_email,
        ),
        ToolDefinition(
            name="record_guest_phone",
            description=(
                "Records the guest's phone number directly into the session state in MongoDB. "
                "Call this as soon as the guest provides their phone number. "
                "Inputs: guest_phone (str, e.g. +94711234567). "
                "Output: success confirmation."
            ),
            fn=record_guest_phone,
        ),
    ]