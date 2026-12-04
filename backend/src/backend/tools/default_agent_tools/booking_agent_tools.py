"""Booking validation, confirmation, and reservation tools."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from backend.service.pms_client import PmsClient, PmsError
from backend.service.state_service import (
    FieldOwnershipError,
    StateConflictError,
    StateMachineError,
    default_state_service,
)
from backend.tools.default_agent_tools.availability_check_agent_tools import (
    check_room_availability,
)
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    booking_summary_hash,
    error_envelope,
    success_envelope,
    validate_positive_int,
    validate_stay_dates,
)
from backend.tools.default_agent_tools.ratePlan_Selection_agent_tools import (
    calculate_hotel_rate,
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _failure(code: str, message: str, kind: str = "validation") -> dict[str, Any]:
    return error_envelope(code, message, kind=kind, retryable=kind == "transient")


def prepare_booking_summary(
    hotel_id: int,
    room_type_id: int,
    rate_plan_id: int,
    check_in: str,
    check_out: str,
    adults: int,
    total_amount: str | int | float | Decimal,
    children: int = 0,
    meal_plan_id: int | None = None,
    currency_code: str = "USD",
    guest_name: str | None = None,
    guest_email: str | None = None,
    guest_phone: str | None = None,
    remarks: str | None = None,
    selected_package_ids: list[int] | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        validate_positive_int(room_type_id, "room_type_id")
        validate_positive_int(rate_plan_id, "rate_plan_id")
        validate_stay_dates(check_in, check_out)
        validate_positive_int(adults, "adults")
        if isinstance(children, bool) or not isinstance(children, int) or children < 0:
            raise ValueError("children must be a non-negative integer.")
        if meal_plan_id is not None:
            validate_positive_int(meal_plan_id, "meal_plan_id")
        amount = Decimal(str(total_amount))
        if not amount.is_finite() or amount < 0:
            raise ValueError("total_amount must be a finite non-negative amount.")
        currency = currency_code.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("currency_code must be a three-letter currency code.")
        if selected_package_ids is not None and any(
            isinstance(item, bool) or not isinstance(item, int) or item <= 0
            for item in selected_package_ids
        ):
            raise ValueError("selected_package_ids must contain positive integers.")
        summary = {
            "hotel_id": hotel_id,
            "room_type_id": room_type_id,
            "rate_plan_id": rate_plan_id,
            "meal_plan_id": meal_plan_id,
            "check_in": check_in,
            "check_out": check_out,
            "adults": adults,
            "children": children,
            "total_amount": str(amount.quantize(Decimal("0.01"))),
            "currency_code": currency,
            "guest_name": guest_name,
            "guest_email": guest_email,
            "guest_phone": guest_phone,
            "remarks": remarks,
            "selected_package_ids": selected_package_ids or [],
        }
        summary["confirmation_token"] = booking_summary_hash(summary)
        return {"success": True, "summary": summary, "data": summary}
    except (ValueError, InvalidOperation) as exc:
        return {"success": False, "error": str(exc), "summary": None, "data": None}


def _field(state: Any, key: str, default: Any = None) -> Any:
    if isinstance(state, dict):
        flow = state.get("booking_flow") or {}
    else:
        flow = getattr(state, "booking_flow", None)
    if isinstance(flow, dict):
        return flow.get(key, default)
    return getattr(flow, key, default) if flow is not None else default


def _shared_field(state: Any, key: str, default: Any = None) -> Any:
    if isinstance(state, dict):
        shared = state.get("shared") or {}
    else:
        shared = getattr(state, "shared", None)
    if isinstance(shared, dict):
        return shared.get(key, default)
    return getattr(shared, key, default) if shared is not None else default



async def _write_booking_flow(ctx: SessionContext, updates: dict[str, Any]) -> None:
    await default_state_service.apply_booking_updates(
        hotel_id=ctx.hotel_id,
        session_id=ctx.session_id,
        updates=updates,
        writer_name="booking",
        max_retries=3,
    )


async def recheck_booking(
    hotel_id: int,
    room_type_id: int,
    rate_plan_id: int,
    check_in: str,
    check_out: str,
    adults: int,
    children: int = 0,
    meal_plan_id: int | None = None,
    currency_code: str | None = None,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    result = await check_room_availability(
        hotel_id, check_in, check_out, room_type_id, pms=pms
    )
    if not result.get("success"):
        return result
    if result.get("available") is not True:
        return {
            "success": True,
            "available": False,
            "reason": result.get("reason", "room_type_unavailable"),
        }
    rate = await calculate_hotel_rate(
        hotel_id=hotel_id,
        rate_plan_id=rate_plan_id,
        start_date=check_in,
        end_date=check_out,
        room_type_id=room_type_id,
        pax_count=adults + children,
        meal_plan_id=meal_plan_id,
        currency_code=currency_code,
        pms=pms,
        children=children,
    )
    if not rate.get("success"):
        return {
            "success": False,
            "error": rate.get("error", "Live rate could not be rechecked."),
            "kind": rate.get("kind", "transient"),
            "retryable": rate.get("retryable", True),
        }
    calculation = rate["calculation"]
    live_total = calculation.get("total_rate")
    return {
        "success": True,
        "available": True,
        "rate_changed": False,
        "total_amount": live_total,
        "currency_code": calculation.get("currency_code"),
        "calculation": calculation,
    }


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    async def validate_handoff(
        check_in: str | None = None,
        check_out: str | None = None,
        room_type_id: int | None = None,
        rate_plan_id: int | None = None,
        meal_plan_id: int | None = None,
        adults: int | None = None,
        children: int | None = None,
    ) -> dict[str, Any]:
        values = {
            "check_in": check_in,
            "check_out": check_out,
            "room_type_id": room_type_id,
            "rate_plan_id": rate_plan_id,
            "adults": adults,
            "children": children,
        }
        missing = [key for key, value in values.items() if value is None]
        if missing:
            return success_envelope({
                "selection_complete": False,
                "action": "handoff_to_availability",
                "missing_details": missing,
            })
        try:
            validate_stay_dates(check_in or "", check_out or "")
            validate_positive_int(room_type_id, "room_type_id")
            validate_positive_int(rate_plan_id, "rate_plan_id")
            validate_positive_int(adults, "adults")
            if isinstance(children, bool) or not isinstance(children, int) or children < 0:
                raise ValueError("children must be a non-negative integer.")
            if meal_plan_id is not None:
                validate_positive_int(meal_plan_id, "meal_plan_id")
        except ValueError as exc:
            return _failure("invalid_booking_handoff", str(exc))
        return success_envelope({
            "selection_complete": True,
            "check_in": check_in,
            "check_out": check_out,
            "room_type_id": room_type_id,
            "rate_plan_id": rate_plan_id,
            "meal_plan_id": meal_plan_id,
            "adults": adults,
            "children": children,
        })

    async def record_selection(
        room_type_id: int,
        rate_plan_id: int,
        meal_plan_id: int | None = None,
    ) -> dict[str, Any]:
        try:
            validate_positive_int(room_type_id, "room_type_id")
            validate_positive_int(rate_plan_id, "rate_plan_id")
            if meal_plan_id is not None:
                validate_positive_int(meal_plan_id, "meal_plan_id")
        except ValueError as exc:
            return _failure("invalid_booking_selection", str(exc))
        writes: dict[str, Any] = {
            "room_type_id": room_type_id,
            "rate_plan_id": rate_plan_id,
        }
        if meal_plan_id is not None:
            writes["meal_plan_id"] = meal_plan_id
        return success_envelope({
            "selection_recorded": True,
            "room_assignment_internal": True,
        }, state_writes=writes)

    async def record_remarks(remarks: str | None) -> dict[str, Any]:
        if remarks is not None and not isinstance(remarks, str):
            return _failure("invalid_remarks", "Remarks must be text or null.")
        clean = remarks.strip() if remarks else None
        if clean and len(clean) > 2000:
            return _failure("invalid_remarks", "Remarks must be no longer than 2000 characters.")
        return success_envelope({
            "remarks_recorded": True,
            "special_requests": clean,
            "declined": clean is None,
        })

    async def record_guest_name(guest_name: str) -> dict[str, Any]:
        clean = guest_name.strip() if isinstance(guest_name, str) else ""
        if len(clean) < 2 or len(clean) > 200:
            return _failure("invalid_guest_name", "Provide a valid guest name.")
        return success_envelope({"recorded": True, "field": "guest_name"}, state_writes={"guest_name": clean})

    async def record_guest_email(guest_email: str) -> dict[str, Any]:
        clean = guest_email.strip() if isinstance(guest_email, str) else ""
        if len(clean) > 320 or not _EMAIL_RE.fullmatch(clean):
            return error_envelope("validation_error", "Provide a valid guest email address.", kind="validation")
        return success_envelope({"recorded": True}, state_writes={"guest_email": clean})

    async def record_guest_phone(guest_phone: str) -> dict[str, Any]:
        clean = guest_phone.strip() if isinstance(guest_phone, str) else ""
        digits = re.sub(r"\D", "", clean)
        if not 7 <= len(digits) <= 15:
            return error_envelope("validation_error", "Provide a valid guest phone number.", kind="validation")
        return success_envelope({"recorded": True}, state_writes={"guest_phone": clean})

    async def verify_booking_complete(
        guest_name: str | None = None,
        guest_email: str | None = None,
        guest_phone: str | None = None,
    ) -> dict[str, Any]:
        missing = []
        if not guest_name or len(guest_name.strip()) < 2:
            missing.append("guest_name")
        if not guest_email or not _EMAIL_RE.fullmatch(guest_email.strip()):
            missing.append("guest_email")
        if not guest_phone or not 7 <= len(re.sub(r"\D", "", guest_phone)) <= 15:
            missing.append("guest_phone")
        return success_envelope({
            "details_complete": not missing,
            "missing_fields": missing,
            "action": "back_to_coordinator" if not missing else "collect_missing_fields",
        })

    async def save_guest_details(
        guest_name: str,
        guest_email: str,
        guest_phone: str,
    ) -> dict[str, Any]:
        name = guest_name.strip() if isinstance(guest_name, str) else ""
        email = guest_email.strip() if isinstance(guest_email, str) else ""
        phone = guest_phone.strip() if isinstance(guest_phone, str) else ""
        if len(name) < 2 or len(name) > 200:
            return _failure("invalid_guest_name", "Guest name must contain 2 to 200 characters.")
        if len(email) > 320 or not _EMAIL_RE.fullmatch(email):
            return _failure("invalid_guest_email", "Guest email is invalid.")
        if not 7 <= len(re.sub(r"\D", "", phone)) <= 15:
            return _failure("invalid_guest_phone", "Guest phone is invalid.")
        try:
            await default_state_service.apply_shared_updates(
                hotel_id=ctx.hotel_id,
                session_id=ctx.session_id,
                updates={
                    "guest_name": name,
                    "guest_email": email,
                    "guest_phone": phone,
                },
                writer_name="booking",
                max_retries=3,
            )
        except (FieldOwnershipError, StateConflictError, RuntimeError) as exc:
            return _failure("guest_details_state_failed", str(exc), kind="transient")
        return success_envelope({"saved": True})

    async def prepare(
        room_type_id: int,
        rate_plan_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        meal_plan_id: int | None = None,
        guest_name: str | None = None,
        guest_email: str | None = None,
        guest_phone: str | None = None,
        remarks: str | None = None,
        selected_package_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        rate = await calculate_hotel_rate(
            hotel_id=ctx.hotel_id,
            rate_plan_id=rate_plan_id,
            start_date=check_in,
            end_date=check_out,
            room_type_id=room_type_id,
            pax_count=adults + children,
            meal_plan_id=meal_plan_id,
            pms=ctx.pms,
            children=children,
        )
        if not rate.get("success"):
            return _failure(
                "booking_quote_failed",
                rate.get("error", "The server could not calculate the live booking quote."),
                kind=rate.get("kind", "transient"),
            )
        calculation = rate["calculation"]
        total_amount = calculation.get("total_rate")
        currency_code = calculation.get("currency_code") or "USD"
        result = prepare_booking_summary(
            ctx.hotel_id, room_type_id, rate_plan_id, check_in, check_out,
            adults, total_amount, children, meal_plan_id, currency_code,
            guest_name, guest_email, guest_phone, remarks, selected_package_ids,
        )
        if not result["success"]:
            return _failure("invalid_booking_summary", result["error"])
        summary = result["summary"]
        try:
            await default_state_service.apply_shared_updates(
                hotel_id=ctx.hotel_id,
                session_id=ctx.session_id,
                updates={
                    "room_type_id": room_type_id,
                    "rate_plan_id": rate_plan_id,
                    "meal_plan_id": meal_plan_id,
                    "check_in": datetime.combine(datetime.strptime(check_in, "%Y-%m-%d").date(), datetime.min.time(), tzinfo=timezone.utc),
                    "check_out": datetime.combine(datetime.strptime(check_out, "%Y-%m-%d").date(), datetime.min.time(), tzinfo=timezone.utc),
                    "adults": adults,
                    "children": children,
                },
                writer_name="booking",
                max_retries=3,
            )
            await _write_booking_flow(ctx, {
                "step": "summary_shown",
                "summary_hash": summary["confirmation_token"],
                "quote_amount": Decimal(summary["total_amount"]),
                "currency_code": summary["currency_code"],
                "summary": summary,
            })
        except (FieldOwnershipError, StateConflictError, StateMachineError, RuntimeError) as exc:
            return _failure("booking_state_unavailable", str(exc), kind="transient")
        return success_envelope(summary)

    async def confirm_summary() -> dict[str, Any]:
        try:
            state = await default_state_service.get_state(ctx.session_id, hotel_id=ctx.hotel_id)
        except RuntimeError as exc:
            return _failure("booking_state_unavailable", str(exc), kind="transient")
        confirmation_token = _field(state, "summary_hash") if state is not None else None
        if state is None or not confirmation_token:
            return _failure("confirmation_mismatch", "The booking summary is not the current confirmed summary.")
        try:
            await _write_booking_flow(ctx, {
                "step": "confirmed",
                "confirmed_at": datetime.now(timezone.utc),
            })
        except (FieldOwnershipError, StateConflictError, StateMachineError, RuntimeError) as exc:
            return _failure("booking_confirmation_failed", str(exc), kind="transient")
        return success_envelope({"confirmed": True})

    async def recheck(
        room_type_id: int,
        rate_plan_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        meal_plan_id: int | None = None,
    ) -> dict[str, Any]:
        try:
            state = await default_state_service.get_state(ctx.session_id, hotel_id=ctx.hotel_id)
        except RuntimeError as exc:
            return _failure("booking_state_unavailable", str(exc), kind="transient")
        if state is None:
            return _failure("booking_state_unavailable", "Booking state is unavailable.", kind="transient")
        step = str(_field(state, "step", "")).rsplit(".", 1)[-1].strip().casefold()
        if step != "confirmed":
            return _failure(
                "booking_not_confirmed",
                "The exact booking summary must be confirmed before live recheck.",
                kind="business_rule",
            )
        summary = _field(state, "summary")
        if not isinstance(summary, dict) or summary.get("hotel_id") != ctx.hotel_id:
            return _failure("booking_summary_missing", "The server-stored booking summary is unavailable.")
        if meal_plan_id is None:
            meal_plan_id = summary.get("meal_plan_id")
        supplied_selection = {
            "room_type_id": room_type_id,
            "rate_plan_id": rate_plan_id,
            "check_in": check_in,
            "check_out": check_out,
            "adults": adults,
            "children": children,
            "meal_plan_id": meal_plan_id,
        }
        if any(summary.get(field) != value for field, value in supplied_selection.items()):
            return _failure(
                "booking_selection_mismatch",
                "The live recheck must match the server-stored booking summary.",
                kind="business_rule",
            )
        currency_code = _field(state, "currency_code")
        if not isinstance(currency_code, str) or not re.fullmatch(r"[A-Za-z]{3}", currency_code.strip()):
            return _failure("booking_currency_missing", "The server-stored quote currency is unavailable.")
        if meal_plan_id is not None:
            try:
                validate_positive_int(meal_plan_id, "meal_plan_id")
            except ValueError as exc:
                return _failure("invalid_booking_selection", str(exc))
        stored_meal_plan_id = _shared_field(state, "meal_plan_id")
        if stored_meal_plan_id is not None and meal_plan_id != stored_meal_plan_id:
            return _failure(
                "booking_selection_mismatch",
                "The meal plan does not match the confirmed booking summary.",
            )
        result = await recheck_booking(
            ctx.hotel_id, room_type_id, rate_plan_id, check_in, check_out,
            adults, children, meal_plan_id,
            currency_code=currency_code, pms=ctx.pms,
        )
        if not result.get("success"):
            return error_envelope("booking_recheck_failed", result.get("error", "Live data could not be rechecked."), kind=result.get("kind"), retryable=result.get("retryable", False))
        quote_amount = _field(state, "quote_amount")
        if quote_amount is not None and result.get("available") is True:
            try:
                result["rate_changed"] = (
                    Decimal(str(result.get("total_amount"))) != Decimal(str(quote_amount))
                    or str(result.get("currency_code") or "").strip().upper()
                    != currency_code.strip().upper()
                )
            except (InvalidOperation, TypeError, ValueError):
                return _failure("booking_recheck_invalid_rate", "PMS returned an invalid live rate.", kind="transient")
        if result.get("available") is not True or result.get("rate_changed"):
            return success_envelope(result)
        try:
            await _write_booking_flow(ctx, {"step": "rechecked"})
        except (FieldOwnershipError, StateConflictError, StateMachineError, RuntimeError) as exc:
            return _failure("booking_recheck_state_failed", str(exc), kind="transient")
        return success_envelope(result)

    async def create_booking(
    ) -> dict[str, Any]:
        try:
            state = await default_state_service.get_state(ctx.session_id, hotel_id=ctx.hotel_id)
        except RuntimeError as exc:
            return _failure("booking_state_unavailable", str(exc), kind="transient")
        summary = _field(state, "summary") if state is not None else None
        confirmation_token = _field(state, "summary_hash") if state is not None else None
        if not isinstance(summary, dict) or not confirmation_token:
            return _failure("confirmation_mismatch", "The exact booking summary must be confirmed before reservation.")
        if booking_summary_hash(summary) != confirmation_token:
            return _failure("confirmation_mismatch", "The booking summary has changed since confirmation.")
        if state is None or _field(state, "summary_hash") != confirmation_token:
            return _failure("confirmation_mismatch", "The booking summary is not confirmed in session state.")
        if str(_field(state, "step", "")) not in ("rechecked", "BookingFlowStep.RECHECKED"):
            return _failure("booking_not_rechecked", "Live availability and pricing must be rechecked before reservation.")
        quote_amount = _field(state, "quote_amount")
        if quote_amount is None:
            return _failure("booking_quote_missing", "A server-computed quote is missing.")
        idempotency_key = default_state_service.calculate_idempotency_key(
            ctx.hotel_id, ctx.session_id, confirmation_token
        )
        shared = state.shared
        guest_name = summary.get("guest_name") or shared.guest_name
        guest_email = summary.get("guest_email") or shared.guest_email
        guest_phone = summary.get("guest_phone") or shared.guest_phone
        name_parts = str(guest_name or "").split()
        if not name_parts or not guest_email or not guest_phone:
            return _failure("missing_guest_details", "Guest name, email, and phone are required before reservation creation.")
        first, *last = name_parts
        customer = {
            "name": first,
            "surname": " ".join(last),
            "mail": guest_email,
            "phone": guest_phone,
        }
        payload = {
            "data": [{
                "id": idempotency_key,
                "type": "booking",
                "attributes": {
                    "hotel_id": ctx.hotel_id,
                    "unique_id": idempotency_key,
                    "booking_id": idempotency_key,
                    "status": "tentative",
                    "currency": summary["currency_code"],
                    "amount": str(Decimal(str(quote_amount)).quantize(Decimal("0.01"))),
                    "arrival_date": summary["check_in"],
                    "departure_date": summary["check_out"],
                    "customer": customer,
                    "remarks_guest": summary.get("remarks"),
                    "rooms": [{
                        "hotel_room_type_id": summary["room_type_id"],
                        "room_type_id": str(summary["room_type_id"]),
                        "rate_plan_id": str(summary["rate_plan_id"]),
                        "checkin_date": summary["check_in"],
                        "checkout_date": summary["check_out"],
                        "amount": str(Decimal(str(quote_amount)).quantize(Decimal("0.01"))),
                        "occupancy": {
                            "adults": summary["adults"],
                            "children": summary["children"],
                            "ages": [],
                        },
                    }],
                },
            }],
            "dateTime": datetime.now(timezone.utc).isoformat(),
        }
        try:
            response = await ctx.pms.post_json("/api/reservation/booking-feed", json_data=payload)
        except PmsError as exc:
            return _failure("reservation_creation_failed", str(exc), kind="transient")
        reservation_id = None
        reservation_no = None
        if isinstance(response, dict):
            if response.get("success") is False:
                message = response.get("message") or "The PMS rejected the reservation."
                return _failure("reservation_creation_failed", str(message), kind="business_rule")
            reservation_id = response.get("reservationID") or response.get("reservationId") or response.get("reservation_id") or response.get("id")
            reservation_no = response.get("reservationNo") or response.get("reservation_no")
            response_data = response.get("data")
            if reservation_id is None and isinstance(response_data, list) and response_data:
                first_item = response_data[0]
                if isinstance(first_item, dict):
                    reservation_id = first_item.get("id")
            if reservation_id is None and isinstance(response_data, dict):
                reservation_id = response_data.get("id") or response_data.get("reservationId")
        if not isinstance(reservation_id, (str, int)) or not str(reservation_id).strip():
            return _failure("invalid_reservation_response", "The PMS did not return a reservation reference.", kind="transient")
        try:
            await _write_booking_flow(ctx, {
                "step": "tentative_booked",
                "idempotency_key": idempotency_key,
                "pms_reservation_id": str(reservation_id),
                "pms_reservation_no": str(reservation_no).strip() if reservation_no is not None else str(reservation_id),
            })
        except (FieldOwnershipError, StateConflictError, StateMachineError, RuntimeError) as exc:
            return _failure("reservation_state_update_failed", str(exc), kind="transient")
        return success_envelope({
            "reservation_id": str(reservation_id),
            "status": "tentative",
            "idempotency_key": idempotency_key,
        })

    return [
        ToolDefinition(
            name="validate_booking_handoff",
            description="Checks a booking handoff for required verified stay and selection fields. Inputs: check_in, check_out, room_type_id, rate_plan_id, meal_plan_id, adults, children. Output: complete selection or missing fields for Availability Check.",
            fn=validate_handoff,
        ),
        ToolDefinition(
            name="record_booking_selection",
            description="Records a validated room/rate/meal selection without exposing physical room assignment. Inputs: room_type_id, rate_plan_id, optional meal_plan_id. Output: selection recorded status.",
            fn=record_selection,
        ),
        ToolDefinition(
            name="record_booking_remarks",
            description="Records guest remarks or an explicit decline. Inputs: remarks (string or null). Output: recorded special request or decline.",
            fn=record_remarks,
        ),
        ToolDefinition(
            name="record_guest_name",
            description="Records a validated booking guest name. Inputs: guest_name (string). Output: recorded status.",
            fn=record_guest_name,
        ),
        ToolDefinition(
            name="record_guest_email",
            description="Records a validated booking guest email address. Inputs: guest_email (string). Output: recorded status.",
            fn=record_guest_email,
        ),
        ToolDefinition(
            name="record_guest_phone",
            description="Records a validated booking guest phone number. Inputs: guest_phone (string). Output: recorded status.",
            fn=record_guest_phone,
        ),
        ToolDefinition(
            name="verify_booking_complete",
            description="Checks whether required guest contact details are complete. Inputs: guest_name, guest_email, guest_phone. Output: completeness and missing fields.",
            fn=verify_booking_complete,
        ),
        ToolDefinition(
            name="save_guest_details",
            description="Validates and saves the guest name, email, and phone together in one operation. Inputs: guest_name, guest_email, guest_phone. Output: saved status.",
            fn=save_guest_details,
        ),
        ToolDefinition(
            name="prepare_booking_summary",
            description="Builds a canonical server-computed booking quote for guest confirmation. Inputs: room/rate/meal IDs, exact stay, occupancy, guest details, remarks, and package IDs. Output: verified summary.",
            fn=prepare,
        ),
        ToolDefinition(
            name="confirm_booking_summary",
            description="Confirms the exact server-stored quote for this session. Inputs: none. Output: confirmation status.",
            fn=confirm_summary,
        ),
        ToolDefinition(
            name="recheck_booking",
            description="Rechecks live room availability and price against the stored server quote. Inputs: room/rate/meal IDs, exact stay, and occupancy. Output: current availability and price comparison.",
            fn=recheck,
        ),
        ToolDefinition(
            name="create_booking",
            description="Creates a tentative reservation through the verified PMS contract after quote confirmation and live recheck. Inputs: none. Output: PMS reservation reference and tentative status.",
            fn=create_booking,
        ),
    ]
