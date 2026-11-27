"""Booking agent tools module for the HotelMate Booking Engine.

Provides tools for booking handoff validation, guest contact capture, selection recording,
pre-booking rechecks, hash-locked summary generation, and tentative reservation creation.
All tool implementations are exposed through build_tools(ctx) and operate via ctx.pms and default_state_service.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from typing import Any, Mapping

from backend.service.state_service import default_state_service
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    success_envelope,
)

# ---------------------------------------------------------------------------
# Module-level validation helpers & patterns
# ---------------------------------------------------------------------------

_CARD_DATA_PATTERN = re.compile(
    r"\b(?:\d[ -]*?){13,19}\b"
    r"|\b(?:cvv|cvc|cid)\s*[:=]?\s*\d{3,4}\b"
    r"|\b(?:0[1-9]|1[0-2])[/-](?:\d{2}|\d{4})\b",
    re.IGNORECASE,
)
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_PATTERN = re.compile(r"^\+?[0-9\s\-()]{7,20}$")


def _positive_int(value: Any) -> int | None:
    try:
        val = int(value)
        return val if val > 0 else None
    except (TypeError, ValueError):
        return None


def _non_negative_int(value: Any) -> int | None:
    try:
        val = int(value)
        return val if val >= 0 else None
    except (TypeError, ValueError):
        return None


def _stay_date(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    val = value.strip()
    try:
        date.fromisoformat(val)
        return val
    except ValueError:
        return None


def _money(value: Any) -> float | None:
    try:
        val = float(value)
        return val if val >= 0 else None
    except (TypeError, ValueError):
        return None


def _mask(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) <= 4:
        return "***"
    return f"{cleaned[:2]}***{cleaned[-2:]}"


def _validate_contact(
    name: str | None, email: str | None, phone: str | None
) -> list[str]:
    errors: list[str] = []
    if not name or not name.strip():
        errors.append("Guest name is required.")
    elif len(name.strip()) < 2:
        errors.append("Guest name must be at least 2 characters.")

    if not email or not _EMAIL_PATTERN.match(email.strip()):
        errors.append("Valid guest email is required.")

    if not phone or not _PHONE_PATTERN.match(phone.strip()):
        errors.append("Valid guest phone number is required.")
    return errors


def _validate_notes(notes: str | None) -> tuple[bool, str | None]:
    if not notes:
        return True, None
    if _CARD_DATA_PATTERN.search(notes):
        return False, "Payment card details detected in notes; redact before submitting."
    if len(notes) > 1000:
        return False, "Special requests must not exceed 1000 characters."
    return True, None


def _summary_hash(payload: Mapping[str, Any]) -> str:
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]


def _parse_dt(date_str: str) -> datetime | None:
    """Safely parse ISO date or datetime string."""
    try:
        cleaned = date_str.replace("Z", "+00:00")
        if "T" in cleaned or " " in cleaned:
            return datetime.fromisoformat(cleaned)
        return datetime.fromisoformat(cleaned + "T00:00:00")
    except (ValueError, TypeError, AttributeError):
        return None


# ---------------------------------------------------------------------------
# Tool Builder
# ---------------------------------------------------------------------------

def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build all booking agent tools bound to the active session context."""
    hotel_id = ctx.hotel_id
    pms = ctx.pms

    async def validate_booking_handoff(
        check_in: str,
        check_out: str,
        room_type_id: int,
        rate_plan_id: int,
        meal_plan_id: int | None = None,
        adults: int = 1,
        children: int = 0,
    ) -> dict[str, Any]:
        """Validate that all upstream booking requirements are met before proceeding.

        Inputs: check_in (str), check_out (str), room_type_id (int), rate_plan_id (int), meal_plan_id (int, optional), adults (int), children (int).
        Output: handoff validation status and missing field indicators.
        """
        missing: list[str] = []
        c_in = _stay_date(check_in)
        c_out = _stay_date(check_out)
        rt_id = _positive_int(room_type_id)
        rp_id = _positive_int(rate_plan_id)
        ad = _positive_int(adults)
        ch = _non_negative_int(children)

        if not c_in:
            missing.append("check_in (valid YYYY-MM-DD)")
        if not c_out:
            missing.append("check_out (valid YYYY-MM-DD)")
        if c_in and c_out and c_in >= c_out:
            missing.append("check_out must be after check_in")
        if not rt_id:
            missing.append("room_type_id (positive integer)")
        if not rp_id:
            missing.append("rate_plan_id (positive integer)")
        if ad is None or ad < 1:
            missing.append("adults (at least 1)")
        if ch is None:
            missing.append("children (non-negative integer)")

        if missing:
            return error_envelope(
                "BOOKING_HANDOFF_INCOMPLETE",
                f"Missing or invalid handoff parameters: {', '.join(missing)}",
                details={"missing": missing},
            )

        mp_id = _positive_int(meal_plan_id) if meal_plan_id is not None else None

        default_state_service.apply_booking_updates(
            ctx.session_id,
            room_type_id=rt_id,
            rate_plan_id=rp_id,
            meal_plan_id=mp_id,
            check_in=c_in,
            check_out=c_out,
            adults=ad,
            children=ch or 0,
            step="handoff_validated",
        )

        return success_envelope(
            {
                "valid": True,
                "handoff": {
                    "check_in": c_in,
                    "check_out": c_out,
                    "room_type_id": rt_id,
                    "rate_plan_id": rp_id,
                    "meal_plan_id": mp_id,
                    "adults": ad,
                    "children": ch or 0,
                },
                "status": "handoff_validated",
            }
        )

    async def record_booking_selection(
        room_type_id: int,
        rate_plan_id: int,
        meal_plan_id: int | None = None,
    ) -> dict[str, Any]:
        """Record the guest's confirmed room, rate plan, and optional meal plan selection.

        Inputs: room_type_id (int), rate_plan_id (int), meal_plan_id (int, optional).
        Output: recorded selection summary and validation status.
        """
        rt_id = _positive_int(room_type_id)
        rp_id = _positive_int(rate_plan_id)
        if not rt_id:
            return error_envelope(
                "INVALID_ROOM_TYPE", "room_type_id must be a positive integer"
            )
        if not rp_id:
            return error_envelope(
                "INVALID_RATE_PLAN", "rate_plan_id must be a positive integer"
            )

        mp_id = _positive_int(meal_plan_id) if meal_plan_id is not None else None

        default_state_service.apply_booking_updates(
            ctx.session_id,
            room_type_id=rt_id,
            rate_plan_id=rp_id,
            meal_plan_id=mp_id,
            step="selection_recorded",
        )

        return success_envelope(
            {
                "recorded": True,
                "room_type_id": rt_id,
                "rate_plan_id": rp_id,
                "meal_plan_id": mp_id,
                "step": "selection_recorded",
            }
        )

    async def record_booking_remarks(
        remarks: str | None = None,
    ) -> dict[str, Any]:
        """Record guest special requests or remarks after validating for payment-card safety.

        Inputs: remarks (str, optional special requests).
        Output: confirmation that remarks were recorded safely.
        """
        valid, err = _validate_notes(remarks)
        if not valid:
            return error_envelope("INVALID_REMARKS", err or "Invalid remarks provided.")

        default_state_service.apply_booking_updates(
            ctx.session_id,
            notes=remarks.strip() if remarks else None,
        )

        return success_envelope(
            {
                "recorded": True,
                "has_remarks": bool(remarks and remarks.strip()),
                "remarks_preview": (remarks.strip()[:60] + "...") if remarks and len(remarks.strip()) > 60 else (remarks.strip() if remarks else None),
            }
        )

    async def record_guest_name(guest_name: str) -> dict[str, Any]:
        """Record the primary guest's full name.

        Inputs: guest_name (str, primary guest name).
        Output: confirmation and masked name preview.
        """
        name = guest_name.strip() if isinstance(guest_name, str) else ""
        if len(name) < 2:
            return error_envelope(
                "INVALID_GUEST_NAME", "Guest name must be at least 2 characters."
            )

        default_state_service.update_shared_state(
            ctx.session_id,
            booking_updates={"guest_name": name},
        )

        return success_envelope(
            {
                "recorded": True,
                "field": "guest_name",
                "preview": _mask(name),
            }
        )

    async def record_guest_email(guest_email: str) -> dict[str, Any]:
        """Record the guest's contact email address after format validation.

        Inputs: guest_email (str, valid email address).
        Output: confirmation and masked email preview.
        """
        email = guest_email.strip() if isinstance(guest_email, str) else ""
        if not _EMAIL_PATTERN.match(email):
            return error_envelope(
                "INVALID_GUEST_EMAIL", "A valid email address is required."
            )

        default_state_service.update_shared_state(
            ctx.session_id,
            booking_updates={"guest_email": email},
        )

        return success_envelope(
            {
                "recorded": True,
                "field": "guest_email",
                "preview": _mask(email),
            }
        )

    async def record_guest_phone(guest_phone: str) -> dict[str, Any]:
        """Record the guest's contact phone number after format validation.

        Inputs: guest_phone (str, contact phone number).
        Output: confirmation and masked phone preview.
        """
        phone = guest_phone.strip() if isinstance(guest_phone, str) else ""
        if not _PHONE_PATTERN.match(phone):
            return error_envelope(
                "INVALID_GUEST_PHONE", "A valid phone number (7-20 digits) is required."
            )

        default_state_service.update_shared_state(
            ctx.session_id,
            booking_updates={"guest_phone": phone},
        )

        return success_envelope(
            {
                "recorded": True,
                "field": "guest_phone",
                "preview": _mask(phone),
            }
        )

    async def verify_booking_complete(
        guest_name: str | None = None,
        guest_email: str | None = None,
        guest_phone: str | None = None,
    ) -> dict[str, Any]:
        """Verify that all required guest contact fields and stay details are complete.

        Inputs: guest_name (str, optional override), guest_email (str, optional override), guest_phone (str, optional override).
        Output: completion status, missing fields, and readiness for summary generation.
        """
        state = default_state_service.get_state(ctx.session_id)
        booking_state = (state or {}).get("booking", {})

        name = guest_name or booking_state.get("guest_name")
        email = guest_email or booking_state.get("guest_email")
        phone = guest_phone or booking_state.get("guest_phone")

        contact_errors = _validate_contact(name, email, phone)

        missing_details: list[str] = []
        if not booking_state.get("check_in"):
            missing_details.append("check_in")
        if not booking_state.get("check_out"):
            missing_details.append("check_out")
        if not booking_state.get("room_type_id"):
            missing_details.append("room_type_id")
        if not booking_state.get("rate_plan_id"):
            missing_details.append("rate_plan_id")

        all_errors = contact_errors + missing_details
        if all_errors:
            return error_envelope(
                "BOOKING_INCOMPLETE",
                f"Booking details incomplete: {'; '.join(all_errors)}",
                details={
                    "contact_errors": contact_errors,
                    "missing_details": missing_details,
                    "is_complete": False,
                },
            )

        return success_envelope(
            {
                "is_complete": True,
                "guest_name": _mask(name),
                "guest_email": _mask(email),
                "guest_phone": _mask(phone),
                "ready_for_summary": True,
            }
        )

    async def prepare_booking_summary(
        room_type_id: int,
        rate_plan_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        total_amount: float,
        currency: str,
        children: int = 0,
        meal_plan_id: int | None = None,
        special_requests: str | None = None,
        guest_name: str | None = None,
        guest_email: str | None = None,
        guest_phone: str | None = None,
    ) -> dict[str, Any]:
        """Prepare a hash-locked booking summary for guest review prior to payment.

        Inputs: room_type_id (int), rate_plan_id (int), check_in (str), check_out (str), adults (int), total_amount (float), currency (str), children (int), meal_plan_id (int, optional), special_requests (str, optional), guest_name (str, optional), guest_email (str, optional), guest_phone (str, optional).
        Output: structured booking summary and SHA-256 confirmation_token hash.
        """
        c_in = _stay_date(check_in)
        c_out = _stay_date(check_out)
        rt_id = _positive_int(room_type_id)
        rp_id = _positive_int(rate_plan_id)
        ad = _positive_int(adults)
        ch = _non_negative_int(children) or 0
        amt = _money(total_amount)
        curr = (currency or "").strip().upper()

        if not (c_in and c_out and c_in < c_out and rt_id and rp_id and ad and amt is not None and curr):
            return error_envelope(
                "INVALID_SUMMARY_PAYLOAD",
                "Invalid parameters for booking summary generation.",
            )

        valid_notes, note_err = _validate_notes(special_requests)
        if not valid_notes:
            return error_envelope("INVALID_NOTES", note_err or "Invalid notes.")

        state = default_state_service.get_state(ctx.session_id)
        booking_state = (state or {}).get("booking", {})

        final_name = guest_name or booking_state.get("guest_name")
        final_email = guest_email or booking_state.get("guest_email")
        final_phone = guest_phone or booking_state.get("guest_phone")

        contact_errors = _validate_contact(final_name, final_email, final_phone)
        if contact_errors:
            return error_envelope(
                "INCOMPLETE_CONTACT",
                f"Guest contact details incomplete: {'; '.join(contact_errors)}",
            )

        mp_id = _positive_int(meal_plan_id) if meal_plan_id is not None else booking_state.get("meal_plan_id")

        summary_payload = {
            "hotel_id": hotel_id,
            "room_type_id": rt_id,
            "rate_plan_id": rp_id,
            "meal_plan_id": mp_id,
            "check_in": c_in,
            "check_out": c_out,
            "adults": ad,
            "children": ch,
            "total_amount": amt,
            "currency": curr,
            "guest_name": final_name.strip(),
            "guest_email": final_email.strip(),
            "guest_phone": final_phone.strip(),
            "special_requests": special_requests.strip() if special_requests else None,
        }

        confirmation_token = _summary_hash(summary_payload)

        # Apply to shared session state
        default_state_service.apply_booking_updates(
            ctx.session_id,
            room_type_id=rt_id,
            rate_plan_id=rp_id,
            meal_plan_id=mp_id,
            check_in=c_in,
            check_out=c_out,
            adults=ad,
            children=ch,
            guest_name=final_name.strip(),
            guest_email=final_email.strip(),
            guest_phone=final_phone.strip(),
            notes=special_requests.strip() if special_requests else None,
            total_amount=amt,
            currency=curr,
            summary_hash=confirmation_token,
            step="summary_prepared",
        )

        display_summary = dict(summary_payload)
        display_summary["guest_name"] = _mask(final_name)
        display_summary["guest_email"] = _mask(final_email)
        display_summary["guest_phone"] = _mask(final_phone)

        return success_envelope(
            {
                "summary": display_summary,
                "confirmation_token": confirmation_token,
                "status": "summary_prepared",
                "instructions": (
                    "Present this summary to the guest for explicit confirmation before booking/payment handoff. "
                    "Confirmation token must match during subsequent booking calls."
                ),
            }
        )

    async def confirm_booking_summary(confirmation_token: str) -> dict[str, Any]:
        """Record explicit guest confirmation of the prepared booking summary.

        Inputs: confirmation_token (str, the SHA-256 token returned by prepare_booking_summary).
        Output: confirmation verification result and transition status.
        """
        token = confirmation_token.strip() if isinstance(confirmation_token, str) else ""
        if not token:
            return error_envelope(
                "MISSING_TOKEN", "confirmation_token is required to confirm booking."
            )

        state = default_state_service.get_state(ctx.session_id)
        booking_state = (state or {}).get("booking", {})
        saved_token = booking_state.get("summary_hash")

        if not saved_token:
            return error_envelope(
                "NO_SUMMARY_FOUND",
                "No booking summary found in session state. Call prepare_booking_summary first.",
            )

        if token != saved_token:
            return error_envelope(
                "TOKEN_MISMATCH",
                "Provided confirmation token does not match active summary. Re-present summary to guest.",
            )

        default_state_service.apply_booking_updates(
            ctx.session_id,
            step="confirmed",
        )

        return success_envelope(
            {
                "confirmed": True,
                "confirmation_token": token,
                "step": "confirmed",
                "ready_for_tentative_booking": True,
            }
        )

    async def recheck_booking(
        room_type_id: int,
        rate_plan_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        expected_total: float | None = None,
        meal_plan_id: int | None = None,
    ) -> dict[str, Any]:
        """Perform a real-time availability and pricing sanity check against PMS before finalizing.

        Inputs: room_type_id (int), rate_plan_id (int), check_in (str), check_out (str), adults (int), children (int), expected_total (float, optional), meal_plan_id (int, optional).
        Output: availability confirmation, updated pricing, and price-drift check.
        """
        c_in = _stay_date(check_in)
        c_out = _stay_date(check_out)
        rt_id = _positive_int(room_type_id)
        rp_id = _positive_int(rate_plan_id)
        ad = _positive_int(adults)
        ch = _non_negative_int(children) or 0

        if not (c_in and c_out and c_in < c_out and rt_id and rp_id and ad):
            return error_envelope(
                "INVALID_RECHECK_PARAMS", "Invalid parameters for recheck_booking."
            )

        # 1. Check room availability
        target_in = _parse_dt(c_in)
        target_out = _parse_dt(c_out)

        try:
            avail_resp = await pms.get_room_type_availability(hotel_id)
            avail_records = avail_resp.get("data") if isinstance(avail_resp, dict) and "data" in avail_resp else avail_resp
            if not isinstance(avail_records, list):
                avail_records = []
        except Exception as e:
            return error_envelope("AVAILABILITY_CHECK_FAILED", f"Error checking room availability: {e}")

        room_available = False
        for rec in avail_records:
            if not isinstance(rec, dict):
                continue
            r_rt = rec.get("roomTypeId") or rec.get("room_type_id")
            if r_rt != rt_id:
                continue

            r_from = _parse_dt(str(rec.get("availableFrom") or rec.get("from_date") or ""))
            r_to = _parse_dt(str(rec.get("availableTo") or rec.get("to_date") or ""))
            count = rec.get("availableRooms") or rec.get("available_count") or 0

            if r_from and r_to and target_in and target_out:
                if r_from <= target_in and r_to >= target_out and count > 0:
                    room_available = True
                    break
            elif count > 0:
                room_available = True
                break

        if not room_available:
            return error_envelope(
                "ROOM_UNAVAILABLE",
                "Selected room type is no longer available for the requested stay dates.",
            )

        # 2. Check full-house stop-sell
        try:
            fh_resp = await pms.get_json(
                "/api/ibe/full-house-availability",
                params={"hotelId": hotel_id},
            )
            fh_records = fh_resp.get("data") if isinstance(fh_resp, dict) and "data" in fh_resp else fh_resp
            if isinstance(fh_records, list):
                for rec in fh_records:
                    if not isinstance(rec, dict):
                        continue
                    if rec.get("isFullHouse") or rec.get("stopSell"):
                        f_from = _parse_dt(str(rec.get("startDate") or rec.get("from") or ""))
                        f_to = _parse_dt(str(rec.get("endDate") or rec.get("to") or ""))
                        if f_from and f_to and target_in and target_out:
                            if not (target_out <= f_from or target_in >= f_to):
                                return error_envelope(
                                    "STOP_SELL_ACTIVE",
                                    "The hotel is operating under full-house stop-sell restrictions for these dates.",
                                )
        except Exception:
            # Non-fatal if endpoint unavailable, continue
            pass

        # 3. Re-calculate rate
        calc_params = {
            "hotelId": hotel_id,
            "roomTypeId": rt_id,
            "ratePlanId": rp_id,
            "checkIn": c_in,
            "checkOut": c_out,
            "adults": ad,
            "children": ch,
        }
        if meal_plan_id:
            calc_params["mealPlanId"] = meal_plan_id

        try:
            rate_resp = await pms.get_json(
                "/api/hotelrateplans/calculate-rate",
                params=calc_params,
            )
            rate_data = rate_resp.get("data") if isinstance(rate_resp, dict) and "data" in rate_resp else rate_resp
        except Exception as e:
            return error_envelope("RATE_CALCULATION_FAILED", f"Error rechecking rate: {e}")

        current_total = None
        if isinstance(rate_data, dict):
            current_total = rate_data.get("totalAmount") or rate_data.get("total") or rate_data.get("amount")
        if current_total is not None:
            current_total = float(current_total)

        price_drift = False
        drift_amount = 0.0
        if expected_total is not None and current_total is not None:
            drift_amount = round(abs(current_total - float(expected_total)), 2)
            if drift_amount > 0.01:
                price_drift = True

        default_state_service.apply_booking_updates(
            ctx.session_id,
            step="rechecked",
        )

        return success_envelope(
            {
                "recheck_passed": True,
                "room_available": True,
                "current_total": current_total,
                "price_drift_detected": price_drift,
                "drift_amount": drift_amount,
                "step": "rechecked",
            }
        )

    async def create_tentative_booking(
        summary: dict[str, Any],
        confirmation_token: str,
    ) -> dict[str, Any]:
        """Create a tentative reservation feed entry in PMS prior to payment gateway handoff.

        Inputs: summary (dict, booking summary details), confirmation_token (str, matching SHA-256 token).
        Output: reservation creation response including reservation ID and tentative status.
        """
        token = confirmation_token.strip() if isinstance(confirmation_token, str) else ""
        if not token:
            return error_envelope(
                "MISSING_CONFIRMATION_TOKEN",
                "confirmation_token is required to finalize tentative booking.",
            )

        state = default_state_service.get_state(ctx.session_id)
        booking_state = (state or {}).get("booking", {})

        # Idempotency check: if reservation already created for this session
        existing_res_id = booking_state.get("reservation_id")
        if existing_res_id:
            return success_envelope(
                {
                    "reservation_id": existing_res_id,
                    "status": booking_state.get("booking_status", "tentative"),
                    "already_created": True,
                    "message": "Tentative booking has already been created for this session.",
                }
            )

        saved_token = booking_state.get("summary_hash")
        if not saved_token or saved_token != token:
            return error_envelope(
                "TOKEN_MISMATCH",
                "confirmation_token does not match active booking summary. Please re-confirm summary.",
            )

        # Check step state
        step = booking_state.get("step")
        if step not in ("confirmed", "rechecked"):
            return error_envelope(
                "PRECONDITION_FAILED",
                f"Booking must be in confirmed or rechecked status (current: {step}).",
            )

        # Construct reservation feed payload
        c_in = summary.get("check_in") or booking_state.get("check_in")
        c_out = summary.get("check_out") or booking_state.get("check_out")
        rt_id = summary.get("room_type_id") or booking_state.get("room_type_id")
        rp_id = summary.get("rate_plan_id") or booking_state.get("rate_plan_id")
        mp_id = summary.get("meal_plan_id") or booking_state.get("meal_plan_id")
        ad = summary.get("adults") or booking_state.get("adults", 1)
        ch = summary.get("children") or booking_state.get("children", 0)
        tot = summary.get("total_amount") or booking_state.get("total_amount")
        curr = summary.get("currency") or booking_state.get("currency", "USD")
        g_name = summary.get("guest_name") or booking_state.get("guest_name")
        g_email = summary.get("guest_email") or booking_state.get("guest_email")
        g_phone = summary.get("guest_phone") or booking_state.get("guest_phone")
        notes = summary.get("special_requests") or booking_state.get("notes")

        feed_payload = {
            "hotelId": hotel_id,
            "roomTypeId": rt_id,
            "ratePlanId": rp_id,
            "mealPlanId": mp_id,
            "checkInDate": c_in,
            "checkOutDate": c_out,
            "adults": ad,
            "children": ch,
            "totalAmount": tot,
            "currency": curr,
            "guestName": g_name,
            "guestEmail": g_email,
            "guestPhone": g_phone,
            "specialRequests": notes,
            "status": "tentative",
            "source": "IBE_AI_ASSISTANT",
        }

        try:
            # POST /api/reservation/booking-feed
            pms_resp = await pms.post_json(
                "/api/reservation/booking-feed",
                json_data=feed_payload,
            )
        except Exception as e:
            return error_envelope(
                "PMS_CREATION_FAILED",
                f"Failed to create tentative reservation with PMS: {e}",
            )

        resp_data = pms_resp.get("data") if isinstance(pms_resp, dict) and "data" in pms_resp else pms_resp
        res_id = None
        if isinstance(resp_data, dict):
            res_id = (
                resp_data.get("reservationId")
                or resp_data.get("reservation_id")
                or resp_data.get("id")
            )
        elif isinstance(resp_data, (int, str)):
            res_id = resp_data

        if not res_id:
            # Fallback identifier if PMS response doesn't expose an explicit ID
            res_id = f"TENTATIVE-{hotel_id}-{token[:8].upper()}"

        default_state_service.apply_booking_updates(
            ctx.session_id,
            reservation_id=res_id,
            booking_status="tentative",
            step="tentative_created",
        )

        return success_envelope(
            {
                "reservation_id": res_id,
                "status": "tentative",
                "hotel_id": hotel_id,
                "confirmation_token": token,
                "step": "tentative_created",
                "ready_for_payment": True,
                "message": "Tentative reservation created. Ready for payment processing.",
            }
        )

    return [
        ToolDefinition(
            name="validate_booking_handoff",
            description=(
                "Validate that all upstream booking requirements are met before proceeding. "
                "Inputs: check_in (str), check_out (str), room_type_id (int), rate_plan_id (int), "
                "meal_plan_id (int, optional), adults (int), children (int). "
                "Output: handoff validation status and missing field indicators."
            ),
            fn=validate_booking_handoff,
        ),
        ToolDefinition(
            name="record_booking_selection",
            description=(
                "Record the guest's confirmed room, rate plan, and optional meal plan selection. "
                "Inputs: room_type_id (int), rate_plan_id (int), meal_plan_id (int, optional). "
                "Output: recorded selection summary and validation status."
            ),
            fn=record_booking_selection,
        ),
        ToolDefinition(
            name="record_booking_remarks",
            description=(
                "Record guest special requests or remarks after validating for payment-card safety. "
                "Inputs: remarks (str, optional special requests). "
                "Output: confirmation that remarks were recorded safely."
            ),
            fn=record_booking_remarks,
        ),
        ToolDefinition(
            name="record_guest_name",
            description=(
                "Record the primary guest's full name. "
                "Inputs: guest_name (str, primary guest name). "
                "Output: confirmation and masked name preview."
            ),
            fn=record_guest_name,
        ),
        ToolDefinition(
            name="record_guest_email",
            description=(
                "Record the guest's contact email address after format validation. "
                "Inputs: guest_email (str, valid email address). "
                "Output: confirmation and masked email preview."
            ),
            fn=record_guest_email,
        ),
        ToolDefinition(
            name="record_guest_phone",
            description=(
                "Record the guest's contact phone number after format validation. "
                "Inputs: guest_phone (str, contact phone number). "
                "Output: confirmation and masked phone preview."
            ),
            fn=record_guest_phone,
        ),
        ToolDefinition(
            name="verify_booking_complete",
            description=(
                "Verify that all required guest contact fields and stay details are complete. "
                "Inputs: guest_name (str, optional override), guest_email (str, optional override), guest_phone (str, optional override). "
                "Output: completion status, missing fields, and readiness for summary generation."
            ),
            fn=verify_booking_complete,
        ),
        ToolDefinition(
            name="prepare_booking_summary",
            description=(
                "Prepare a hash-locked booking summary for guest review prior to payment. "
                "Inputs: room_type_id (int), rate_plan_id (int), check_in (str), check_out (str), "
                "adults (int), total_amount (float), currency (str), children (int), "
                "meal_plan_id (int, optional), special_requests (str, optional), "
                "guest_name (str, optional), guest_email (str, optional), guest_phone (str, optional). "
                "Output: structured booking summary and SHA-256 confirmation_token hash."
            ),
            fn=prepare_booking_summary,
        ),
        ToolDefinition(
            name="confirm_booking_summary",
            description=(
                "Record explicit guest confirmation of the prepared booking summary. "
                "Inputs: confirmation_token (str, the SHA-256 token returned by prepare_booking_summary). "
                "Output: confirmation verification result and transition status."
            ),
            fn=confirm_booking_summary,
        ),
        ToolDefinition(
            name="recheck_booking",
            description=(
                "Perform a real-time availability and pricing sanity check against PMS before finalizing. "
                "Inputs: room_type_id (int), rate_plan_id (int), check_in (str), check_out (str), "
                "adults (int), children (int), expected_total (float, optional), meal_plan_id (int, optional). "
                "Output: availability confirmation, updated pricing, and price-drift check."
            ),
            fn=recheck_booking,
        ),
        ToolDefinition(
            name="create_tentative_booking",
            description=(
                "Create a tentative reservation feed entry in PMS prior to payment gateway handoff. "
                "Inputs: summary (dict, booking summary details), confirmation_token (str, matching SHA-256 token). "
                "Output: reservation creation response including reservation ID and tentative status."
            ),
            fn=create_tentative_booking,
        ),
    ]
