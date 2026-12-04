"""Bounded, live-verified room and date alternatives."""

import asyncio
from datetime import timedelta
import hashlib
import json
from typing import Any

from backend.service.pms_client import PmsClient, PmsError, default_pms_client
from backend.service.state_service import default_state_service
from backend.tools.default_agent_tools.availability_check_agent_tools import (
    check_room_availability,
    get_available_room_types_with_rates,
    get_parallel_rate_and_meal_plans,
)
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    classify_residency,
    error_envelope,
    parse_iso_date,
    success_envelope,
    validate_non_negative_int,
    validate_positive_int,
    validate_stay_dates,
)

MAX_SUGGESTION_ROUNDS = 3
MAX_OPTIONS = 12
SEARCH_CONCURRENCY = 4


async def _current_round(hotel_id: int, session_id: str) -> int:
    state = await default_state_service.get_state(session_id, hotel_id=hotel_id)
    if state is None:
        return 0
    value = state.shared.availability_suggestion_round
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _option_id(option: dict[str, Any]) -> str:
    encoded = json.dumps(option, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


async def _search(
    hotel_id: int,
    session_id: str,
    check_in: str,
    check_out: str,
    adults: int,
    children: int,
    original_room_type_id: int | None,
    residency: str | None,
    pms: PmsClient,
    track_round: bool,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        start, end = validate_stay_dates(check_in, check_out)
        validate_positive_int(adults, "adults")
        validate_non_negative_int(children, "children")
        if original_room_type_id is not None:
            validate_positive_int(original_room_type_id, "room_type_id")
        if residency is not None and not isinstance(residency, str):
            raise ValueError("residency must be text when provided.")
        round_number = await _current_round(hotel_id, session_id)
        if track_round and round_number >= MAX_SUGGESTION_ROUNDS:
            return error_envelope(
                "suggestion_round_limit",
                "No more availability-suggestion searches are allowed in this booking flow.",
                kind="precondition",
            )
        if residency not in {"local", "foreign"}:
            state = await default_state_service.get_state(session_id, hotel_id=hotel_id)
            state_residency = getattr(getattr(state, "shared", None), "residency", None) if state else None
            state_country = getattr(getattr(state, "shared", None), "country", None) if state else None
            residency = state_residency if state_residency in {"local", "foreign"} else (
                classify_residency(state_country) if isinstance(state_country, str) else None
            )
        if residency not in {"local", "foreign"}:
            raise ValueError("residency is required; local or foreign guest type must be preserved.")
        room_names: dict[int, str] = {}
        for row in await pms.get_hotel_room_types(hotel_id):
            identity = row.get("hotelRoomTypeID", row.get("roomTypeID"))
            if isinstance(identity, int):
                room_names.setdefault(
                    identity, str(row.get("roomType") or row.get("roomTypeName") or "Room")
                )
        gate = asyncio.Semaphore(SEARCH_CONCURRENCY)

        async def search_offset(offset: int) -> list[dict[str, Any]]:
            shifted_in = (start + timedelta(days=offset)).isoformat()
            shifted_out = (end + timedelta(days=offset)).isoformat()
            async with gate:
                room_result = await get_available_room_types_with_rates(
                    hotel_id, shifted_in, shifted_out, adults, children,
                    pms=pms, residency=residency,
                )
            if not room_result.get("success"):
                if offset == 0:
                    raise PmsError(
                        str((room_result.get("error") or {}).get("message", "Room search failed."))
                        if isinstance(room_result.get("error"), dict)
                        else "Room search failed.",
                        "pms_error",
                    )
                return []
            candidates = [
                candidate for candidate in room_result["data"]["room_types"]
                if offset > 0 or candidate["room_type_id"] != original_room_type_id
            ]

            async def check_candidate(candidate: dict[str, Any]) -> dict[str, Any] | None:
                room_id = candidate["room_type_id"]
                async with gate:
                    availability = await check_room_availability(
                        hotel_id, shifted_in, shifted_out, room_id, pms=pms
                    )
                    if availability.get("success") is not True or availability.get("available") is not True:
                        return None
                    plan_result = await get_parallel_rate_and_meal_plans(
                        hotel_id, room_id, shifted_in, shifted_out, adults, children,
                        pms=pms, residency=residency, skip_availability_check=True,
                    )
                if not plan_result.get("success"):
                    return None
                rate_plans = plan_result["data"]["rate_plans"]
                meal_plans = plan_result["data"]["meal_plans"]
                if not rate_plans or not meal_plans:
                    return None
                option = {
                    "room_type_id": room_id,
                    "room_type": room_names.get(room_id, candidate.get("name") or "Room"),
                    "check_in": shifted_in,
                    "check_out": shifted_out,
                    "adults": adults,
                    "children": children,
                    "residency": residency,
                    "rate_plans": rate_plans,
                    "meal_plans": meal_plans,
                    "reason": "same_dates_other_room" if offset == 0 else "nearby_dates",
                }
                option["option_id"] = _option_id(option)
                return option

            found = await asyncio.gather(*(check_candidate(c) for c in candidates))
            return [option for option in found if option is not None]

        per_offset = await asyncio.gather(*(search_offset(offset) for offset in range(0, 8)))
        options = [option for group in per_offset for option in group][:MAX_OPTIONS]
        next_round = round_number + 1 if track_round else round_number
        result = success_envelope({
            "round": next_round,
            "round_limit": MAX_SUGGESTION_ROUNDS,
            "options": options,
            "count": len(options),
            "no_match": not options,
        })
        if track_round:
            result["state_writes"] = {"availability_suggestion_round": next_round}
        return result
    except (ValueError, PmsError, RuntimeError) as exc:
        return error_envelope(
            "suggestion_search_failed",
            str(exc),
            kind="validation" if isinstance(exc, ValueError) else "transient",
            retryable=not isinstance(exc, ValueError),
        )


async def search_availability_suggestions(
    check_in: str,
    check_out: str,
    adults: int,
    children: int = 0,
    room_type_id: int | None = None,
    residency: str | None = None,
    hotel_id: int = 1,
    session_id: str = "default",
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    return await _search(
        hotel_id, session_id, check_in, check_out, adults, children,
        room_type_id, residency, pms or default_pms_client, track_round=True,
    )


async def confirm_suggested_option(
    option_id: str,
    guest_confirmed: bool,
    check_in: str,
    check_out: str,
    adults: int,
    children: int = 0,
    room_type_id: int | None = None,
    residency: str | None = None,
    hotel_id: int = 1,
    session_id: str = "default",
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    if guest_confirmed is not True:
        return error_envelope(
            "guest_confirmation_required",
            "The guest must explicitly accept the exact suggested option.",
            kind="precondition",
        )
    if not isinstance(option_id, str) or not option_id.strip():
        return error_envelope("invalid_option_id", "A suggested option ID is required.", kind="validation")
    current_round = await _current_round(hotel_id, session_id)
    if current_round < 1:
        return error_envelope("suggestion_not_found", "No suggestion has been offered in this booking flow.", kind="precondition")
    latest = await _search(
        hotel_id, session_id, check_in, check_out, adults, children,
        room_type_id, residency, pms or default_pms_client, track_round=False,
    )
    if not latest.get("success"):
        return latest
    selected = next(
        (
            option for option in latest["data"]["options"]
            if option["option_id"] == option_id
        ),
        None,
    )
    if selected is None:
        return error_envelope(
            "suggestion_no_longer_available",
            "The selected option is no longer available; refresh suggestions before continuing.",
            kind="precondition",
        )
    live = await check_room_availability(
        hotel_id,
        selected["check_in"],
        selected["check_out"],
        selected["room_type_id"],
        pms=pms,
    )
    if live.get("success") is not True or live.get("available") is not True:
        return error_envelope(
            "suggestion_no_longer_available",
            "The selected option is no longer available; refresh suggestions before continuing.",
            kind="precondition",
        )
    return success_envelope(
        {
            "confirmed": True,
            "selected_option": selected,
            "handoff_to_availability_check": True,
        },
        state_writes={
            "check_in": selected["check_in"],
            "check_out": selected["check_out"],
            "adults": selected["adults"],
            "children": selected["children"],
            "room_type_id": selected["room_type_id"],
        },
    )


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    async def search(
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        room_type_id: int | None = None,
        residency: str | None = None,
    ) -> dict[str, Any]:
        return await search_availability_suggestions(
            check_in, check_out, adults, children, room_type_id, residency,
            ctx.hotel_id, ctx.session_id, ctx.pms,
        )

    async def confirm(
        option_id: str,
        guest_confirmed: bool,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        room_type_id: int | None = None,
        residency: str | None = None,
    ) -> dict[str, Any]:
        return await confirm_suggested_option(
            option_id, guest_confirmed, check_in, check_out, adults, children,
            room_type_id, residency, ctx.hotel_id, ctx.session_id, ctx.pms,
        )

    return [
        ToolDefinition(
            name="search_availability_suggestions",
            description="Searches verified same-date room alternatives and nearby dates for a rate plan after the requested stay has no match. Inputs: exact check_in/check_out, adults, children, optional room_type_id and residency. Output: currently available options, at most three search rounds.",
            fn=search,
        ),
        ToolDefinition(
            name="confirm_suggested_option",
            description="Revalidates and records an option only after explicit guest acceptance. Inputs: option_id, guest_confirmed, exact stay, occupancy, optional room_type_id/residency. Output: current selected option and handoff to Availability Check.",
            fn=confirm,
        ),
    ]