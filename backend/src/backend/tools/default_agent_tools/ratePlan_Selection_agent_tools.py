"""
Rate Plan Selection tools bound to SessionContext.
All PMS calls are made through ctx.pms (PmsClient) for consistent auth and testability.
Endpoints used:
  GET /api/hotelrateplans/hotel/{hotelId}         — hotel rate plan catalogue
  GET /api/hotelrateplans/availability/{hotelId}  — date/room-filtered rate availability
  GET /api/hotelrateplans/calculate-rate          — total and daily rate calculation
"""

from datetime import date
from typing import Any

from backend.service.pms_client import PmsError
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    parse_iso_date,
    success_envelope,
    validate_non_negative_int,
    validate_positive_int,
    validate_stay_dates,
)


def _public_rate_plan(rate_plan: dict[str, Any]) -> dict[str, Any]:
    """Map a PMS rate plan record to a guest-safe public dict."""
    public: dict[str, Any] = {
        "rate_plan_id": (
            rate_plan.get("hotelRatePlanID")
            or rate_plan.get("ratePlanID")
            or rate_plan.get("rateCodeId")
        ),
        "record_id": rate_plan.get("recordID"),
        "rate_date": rate_plan.get("rateDate"),
        "default_rate": rate_plan.get("defaultRate"),
        "pax1": rate_plan.get("pax1"),
        "pax2": rate_plan.get("pax2"),
        "pax3": rate_plan.get("pax3"),
        "pax4": rate_plan.get("pax4"),
        "pax5": rate_plan.get("pax5"),
        "pax6": rate_plan.get("pax6"),
        "pax7": rate_plan.get("pax7"),
        "pax8": rate_plan.get("pax8"),
        "child_rate": rate_plan.get("child"),
        "date_from": rate_plan.get("dateFrom"),
        "date_to": rate_plan.get("dateTo"),
        "sell_mode": rate_plan.get("sellMode"),
        "rate_mode": rate_plan.get("rateMode"),
        "room_type_id": rate_plan.get("roomTypeID"),
        "primary_occupancy": rate_plan.get("primaryOccupancy"),
    }
    for src_key, dst_key in (
        ("currencyCode", "currency_code"),
        ("currency_code", "currency_code"),
        ("rateCode", "rate_code"),
        ("rateCodeId", "rate_code_id"),
        ("name", "name"),
        ("title", "title"),
        ("description", "description"),
    ):
        if src_key in rate_plan:
            public[dst_key] = rate_plan[src_key]
    return public


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build context-bound rate plan tools."""
    hotel_id = ctx.hotel_id
    pms = ctx.pms

    # ------------------------------------------------------------------ #
    # Private PMS helpers (not exposed to the LLM)                       #
    # ------------------------------------------------------------------ #

    async def _fetch_hotel_rate_plans(is_cm_active: bool | None = None) -> list[dict[str, Any]]:
        """Fetch the hotel rate plan catalogue from GET /api/hotelrateplans/hotel/{hotelId}."""
        params: dict[str, Any] = {}
        if is_cm_active is not None:
            params["isCmActive"] = is_cm_active
        payload = await pms.get_json(
            f"/api/hotelrateplans/hotel/{hotel_id}",
            params=params or None,
        )
        if isinstance(payload, dict):
            payload = payload.get("items") or payload.get("data") or []
        if not isinstance(payload, list):
            raise PmsError("PMS returned invalid rate-plan list.")
        plans = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            rate_plan_id = (
                item.get("hotelRatePlanID") or item.get("ratePlanID") or item.get("rateCodeId")
            )
            if isinstance(rate_plan_id, bool) or not isinstance(rate_plan_id, int) or rate_plan_id <= 0:
                continue
            plans.append(item)
        return plans

    async def _fetch_rate_availability(
        start_date: str,
        end_date: str,
        rate_code_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch date-filtered rate plans from GET /api/hotelrateplans/availability/{hotelId}."""
        return await pms.get_hotel_rateplans_availability(
            hotel_id=hotel_id,
            start_date=f"{start_date}T00:00:00",
            end_date=f"{end_date}T00:00:00",
            rate_code_id=rate_code_id,
        )

    async def _fetch_calculate_rate(
        rate_plan_id: int,
        room_type_id: int | None,
        start_date: str | None,
        end_date: str | None,
        pax_count: int | None,
        meal_plan_id: int | None,
        currency_code: str | None,
    ) -> dict[str, Any]:
        """Call GET /api/hotelrateplans/calculate-rate and return the raw payload."""
        params: dict[str, Any] = {
            "hotelId": hotel_id,
            "ratePlanId": rate_plan_id,
        }
        if room_type_id is not None:
            params["roomTypeId"] = room_type_id
        if start_date is not None:
            params["startDate"] = parse_iso_date(start_date, "start_date").isoformat()
        if end_date is not None:
            params["endDate"] = parse_iso_date(end_date, "end_date").isoformat()
        if pax_count is not None:
            params["paxCount"] = pax_count
        if meal_plan_id is not None:
            params["mealPlanId"] = meal_plan_id
        if currency_code is not None:
            params["currencyCode"] = currency_code
        payload = await pms.get_json("/api/hotelrateplans/calculate-rate", params=params)
        if not isinstance(payload, dict):
            raise PmsError("PMS returned invalid rate calculation.")
        return payload

    # ------------------------------------------------------------------ #
    # LLM-visible tool functions                                          #
    # ------------------------------------------------------------------ #

    async def find_room_types_with_rateplans(
        check_in: str,
        check_out: str,
        adults: int,
        children: int,
        country: str | None = None,
    ) -> dict[str, Any]:
        """Phase 1: Find room types that have rate plans for the entire stay."""
        try:
            cin, cout = validate_stay_dates(check_in, check_out)
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")

            import asyncio
            rate_plans, room_types = await asyncio.gather(
                pms.get_hotel_rateplans_availability(
                    hotel_id=hotel_id,
                    start_date=cin.isoformat(),
                    end_date=cout.isoformat(),
                ),
                pms.get_hotel_room_types(hotel_id),
                return_exceptions=False,
            )
        except Exception as exc:
            return error_envelope("rateplans_fetch_failed", str(exc), kind="transient", retryable=True)

        rooms_with_rates: dict[int, list[dict[str, Any]]] = {}
        for rp in (rate_plans or []):
            rt_id = rp.get("roomTypeID") or rp.get("roomTypeId")
            if rt_id:
                rooms_with_rates.setdefault(rt_id, []).append(rp)

        matching_rooms = []
        for rt in (room_types or []):
            if rt.get("finAct") is True:  # FinAct=true means deactivated in HotelMate
                continue
            rt_id = rt.get("hotelRoomTypeID") or rt.get("roomTypeID")
            if not rt_id or rt_id not in rooms_with_rates:
                continue
            matching_rooms.append({
                "room_type_id": rt_id,
                "name": rt.get("roomType") or rt.get("name") or f"Room Type {rt_id}",
                "rate_plan_count": len(rooms_with_rates[rt_id]),
                "adult_space": rt.get("adultSpace") or 2,
                "child_space": rt.get("childSpace") or 0,
            })

        return success_envelope(data={
            "room_types": matching_rooms,
            "count": len(matching_rooms),
            "check_in": cin.isoformat(),
            "check_out": cout.isoformat(),
        })

    async def find_available_rateplans(
        room_type_id: int,
        check_in: str,
        check_out: str,
        adults: int,
        children: int,
        country: str | None = None,
    ) -> dict[str, Any]:
        """Phase 2: Find rate plans available for the selected room type and stay dates."""
        try:
            validate_positive_int(room_type_id, "room_type_id")
            cin, cout = validate_stay_dates(check_in, check_out)
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
            rates = await _fetch_rate_availability(cin.isoformat(), cout.isoformat())
        except Exception as exc:
            return error_envelope("rateplans_fetch_failed", str(exc), kind="transient", retryable=True)

        room_rates = [
            r for r in (rates or [])
            if (r.get("roomTypeID") or r.get("roomTypeId")) == room_type_id
        ] or list(rates or [])

        rate_options = []
        for r in room_rates:
            r_id = r.get("hotelRatePlanID") or r.get("ratePlanID") or r.get("recordID")
            r_name = r.get("rateCode") or r.get("name") or f"Rate Plan {r_id}"
            rate_options.append({
                "rate_plan_id": r_id,
                "name": r_name,
                "default_rate": r.get("defaultRate") or r.get("pax1"),
                "room_type_id": room_type_id,
                "rate_date": r.get("rateDate"),
            })

        return success_envelope(data={
            "room_type_id": room_type_id,
            "rate_plans": rate_options,
            "count": len(rate_options),
            "check_in": cin.isoformat(),
            "check_out": cout.isoformat(),
        })

    async def check_rate_plan_availability(
        start_date: str,
        end_date: str,
        room_type_id: int,
        adults: int,
        children: int,
    ) -> dict[str, Any]:
        """Verify night-by-night rate plan coverage for the selected room and entire stay."""
        try:
            validate_positive_int(room_type_id, "room_type_id")
            validate_positive_int(adults, "adults")
            validate_non_negative_int(children, "children")
            start = parse_iso_date(start_date, "start_date")
            end = parse_iso_date(end_date, "end_date")
            if end <= start:
                raise ValueError("end_date must be after start_date.")
            rows = await _fetch_rate_availability(start.isoformat(), end.isoformat())
        except Exception as exc:
            return error_envelope("rate_availability_error", str(exc), kind="transient", retryable=True)

        nights = [
            date.fromordinal(start.toordinal() + offset)
            for offset in range((end - start).days)
        ]
        if not nights:
            return error_envelope("validation_error", "The stay must include at least one night.", kind="validation")

        plans_by_night: dict[date, set[int]] = {night: set() for night in nights}
        plan_rows: dict[int, list[dict[str, Any]]] = {}

        for row in (rows or []):
            room_id = row.get("roomTypeID")
            if isinstance(room_id, bool) or not isinstance(room_id, int) or room_id <= 0:
                continue
            if room_id != room_type_id:
                continue
            rate_plan_id = (
                row.get("hotelRatePlanID") or row.get("ratePlanID") or row.get("rateCodeId")
            )
            if isinstance(rate_plan_id, bool) or not isinstance(rate_plan_id, int) or rate_plan_id <= 0:
                continue
            rate_date_value = row.get("rateDate")
            if not isinstance(rate_date_value, str):
                continue
            try:
                rate_date = parse_iso_date(rate_date_value, "rateDate")
            except ValueError:
                continue
            if rate_date not in plans_by_night:
                continue
            plans_by_night[rate_date].add(rate_plan_id)
            plan_rows.setdefault(rate_plan_id, []).append(row)

        common_plan_ids = (
            set.intersection(*(plans_by_night[n] for n in nights))
            if nights else set()
        )
        missing_dates = [n.isoformat() for n in nights if not plans_by_night[n]]
        available_plans = [
            _public_rate_plan(row)
            for plan_id in sorted(common_plan_ids)
            for row in sorted(plan_rows[plan_id], key=lambda r: r.get("rateDate", ""))
        ]

        return success_envelope(data={
            "available": bool(common_plan_ids),
            "reason": None if common_plan_ids else "no_rate_plan_covers_entire_stay",
            "stay": {
                "check_in": start.isoformat(),
                "check_out": end.isoformat(),
                "nights": len(nights),
            },
            "room_type_id": room_type_id,
            "adults": adults,
            "children": children,
            "rate_plan_ids": sorted(common_plan_ids),
            "rate_plans": available_plans,
            "count": len(common_plan_ids),
            "missing_dates": missing_dates,
        })

    async def offer_rate_plans(is_cm_active: bool | None = None) -> dict[str, Any]:
        """List live rate plans for the hotel."""
        try:
            plans = await _fetch_hotel_rate_plans(is_cm_active)
        except Exception as exc:
            return error_envelope("rate_plans_error", str(exc), kind="transient", retryable=True)

        public_plans = [_public_rate_plan(item) for item in plans]
        return success_envelope(data={
            "rate_plans": public_plans,
            "count": len(public_plans),
        })

    async def calculate_rate(
        rate_plan_id: int,
        start_date: str | None = None,
        end_date: str | None = None,
        currency_code: str | None = None,
        meal_plan_id: int | None = None,
        room_type_id: int | None = None,
        pax_count: int | None = None,
    ) -> dict[str, Any]:
        """Calculate total and daily rates for a rate plan and stay dates."""
        try:
            validate_positive_int(rate_plan_id, "rate_plan_id")
            if meal_plan_id is not None:
                validate_positive_int(meal_plan_id, "meal_plan_id")
            if room_type_id is not None:
                validate_positive_int(room_type_id, "room_type_id")
            if pax_count is not None:
                validate_positive_int(pax_count, "pax_count")
            if (start_date is None) != (end_date is None):
                raise ValueError("start_date and end_date must be provided together.")
            if start_date is not None and end_date is not None:
                s = parse_iso_date(start_date, "start_date")
                e = parse_iso_date(end_date, "end_date")
                if e <= s:
                    raise ValueError("end_date must be after start_date.")
            payload = await _fetch_calculate_rate(
                rate_plan_id=rate_plan_id,
                room_type_id=room_type_id,
                start_date=start_date,
                end_date=end_date,
                pax_count=pax_count,
                meal_plan_id=meal_plan_id,
                currency_code=currency_code,
            )
        except Exception as exc:
            return error_envelope("calculate_rate_error", str(exc), kind="transient", retryable=True)

        daily_rates = payload.get("dailyRates")
        if daily_rates is not None and not isinstance(daily_rates, list):
            daily_rates = None

        return success_envelope(data={
            "calculation": {
                "hotel_id": payload.get("hotelId", hotel_id),
                "rate_plan_id": payload.get("ratePlanId", rate_plan_id),
                "currency_code": payload.get("currencyCode", currency_code),
                "meal_plan_id": payload.get("mealPlanId", meal_plan_id),
                "room_type_id": payload.get("roomTypeId", room_type_id),
                "start_date": payload.get("startDate", start_date),
                "end_date": payload.get("endDate", end_date),
                "pax_count": payload.get("paxCount", pax_count),
                "total_days": payload.get("totalDays"),
                "total_rate": payload.get("totalRate"),
                "average_rate": payload.get("averageRate"),
                "child_rate": payload.get("childRate"),
                "daily_rates": daily_rates,
            },
        })

    async def select_rate_plan(rate_plan_id: int) -> dict[str, Any]:
        """Validate a live PMS rate plan and record the selection."""
        try:
            validate_positive_int(rate_plan_id, "rate_plan_id")
            plans = await _fetch_hotel_rate_plans()
        except Exception as exc:
            return error_envelope("select_rate_plan_error", str(exc), kind="transient", retryable=True)

        selected = next(
            (
                item for item in plans
                if (
                    item.get("hotelRatePlanID") or item.get("ratePlanID") or item.get("rateCodeId")
                ) == rate_plan_id
            ),
            None,
        )
        if selected is None:
            return error_envelope(
                "rate_plan_not_found",
                "The rate plan is not available for this hotel.",
                kind="business_rule",
                retryable=False,
            )

        public = _public_rate_plan(selected)
        writes: dict[str, Any] = {"rate_plan_id": rate_plan_id}
        for field in ("residency", "country"):
            value = public.get(field)
            if isinstance(value, str) and value:
                writes[field] = value

        return success_envelope(
            data={"selected": public, "confirmed_in_booking": False},
            state_writes=writes,
        )

    async def remove_rate_plan(rate_plan_id: int) -> dict[str, Any]:
        """Remove a rate plan selection before the booking is confirmed."""
        try:
            validate_positive_int(rate_plan_id, "rate_plan_id")
        except ValueError as exc:
            return error_envelope("validation_error", str(exc), kind="validation", retryable=False)

        return success_envelope(
            data={"removed_rate_plan_id": rate_plan_id, "removed": True, "confirmed_in_booking": False},
            state_writes={"rate_plan_id": None},
        )

    return [
        ToolDefinition(
            name="find_room_types_with_rateplans",
            description=(
                "Phase 1: Finds room types that have rate plans for the entire stay. "
                "Inputs: check_in (ISO date), check_out (ISO date), adults (int>=1), "
                "children (int>=0), country (optional str). "
                "Output: room_types list with room_type_id, name, and rate_plan_count."
            ),
            fn=find_room_types_with_rateplans,
        ),
        ToolDefinition(
            name="find_available_rateplans",
            description=(
                "Phase 2: Finds available rate plans for the selected room type and stay dates. "
                "Inputs: room_type_id (positive int), check_in (ISO date), check_out (ISO date), "
                "adults (int>=1), children (int>=0), country (optional str). "
                "Output: rate_plans list with rate_plan_id, name, default_rate, and count."
            ),
            fn=find_available_rateplans,
        ),
        ToolDefinition(
            name="check_rate_plan_availability",
            description=(
                "Verifies night-by-night rate plan coverage for the selected room and entire stay. "
                "Inputs: start_date (ISO date), end_date (ISO date), room_type_id (positive int), "
                "adults (int>=1), children (int>=0). "
                "Output: available bool, rate_plan_ids covering the full stay, and missing_dates."
            ),
            fn=check_rate_plan_availability,
        ),
        ToolDefinition(
            name="offer_rate_plans",
            description=(
                "Lists the hotel's live rate plan catalogue. "
                "Inputs: is_cm_active (optional bool to filter channel-manager plans). "
                "Output: rate_plans list with rate_plan_id, room_type_id, currency, and prices."
            ),
            fn=offer_rate_plans,
        ),
        ToolDefinition(
            name="calculate_rate",
            description=(
                "Calculates total and daily rates for a rate plan, stay dates, and occupancy. "
                "Inputs: rate_plan_id (int), start_date (ISO date), end_date (ISO date), "
                "currency_code (optional str), meal_plan_id (optional int), "
                "room_type_id (optional int), pax_count (optional int). "
                "Output: calculation with total_rate, average_rate, child_rate, and daily_rates."
            ),
            fn=calculate_rate,
        ),
        ToolDefinition(
            name="select_rate_plan",
            description=(
                "Validates and records the guest's rate plan selection before booking. "
                "Inputs: rate_plan_id (int). "
                "Output: selected rate plan details and confirmed_in_booking=False."
            ),
            fn=select_rate_plan,
        ),
        ToolDefinition(
            name="remove_rate_plan",
            description=(
                "Removes a rate plan selection before the booking is confirmed. "
                "Inputs: rate_plan_id (int). "
                "Output: removed bool and confirmation of removal."
            ),
            fn=remove_rate_plan,
        ),
    ]