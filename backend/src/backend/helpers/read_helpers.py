"""Read-class default nano helpers (1-10, 14, 17)."""

import asyncio
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from backend.gateway import Helper, Permit
from backend.helpers.client import PmsHelperClient
from backend.helpers.models import (
    CandidateCheckInput,
    CandidateCheckResult,
    CountryInfo,
    DailyRateBreakdown,
    HelperError,
    HelperResult,
    HotelProfile,
    IbeConfig,
    MealPlan,
    MinStayRow,
    PackageInfo,
    PriceObject,
    RateCalculation,
    RatePlan,
    RoomAvailabilityRow,
    RoomType,
    RoomTypeImage,
)


def _dec(value: object, default: str = "0") -> Decimal:
    if value is None or value == "":
        return Decimal(default)
    return Decimal(str(value))


def _parse_date(value: object) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    text = str(value).strip()
    return date.fromisoformat(text[:10])


def _unwrap_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("data", "items", "results", "value"):
            nested = payload.get(key)
            if isinstance(nested, list):
                return [item for item in nested if isinstance(item, dict)]
        return [payload]
    return []


# -- Helper 1: Hotel profile -------------------------------------------------


async def get_hotel_profile(
    client: PmsHelperClient, caller_id: str
) -> HelperResult[HotelProfile]:
    """Helper 1: GET /api/ibe/hotels/by-guid/{hotelGuid} (session-cached)."""
    ctx = client.session()
    cached = client.static_cache.get_profile(ctx.hotel_id, ctx.session_id)
    if cached is not None:
        return HelperResult(
            data=cached,
            source="cache:session:hotel_profile",
            fetched_at=datetime.now(tz=UTC),
            trace_id=ctx.trace_id,
        )

    async def _call(_permit: Permit) -> HelperResult[HotelProfile]:
        resp = await client.send(
            Helper.HOTEL_PROFILE,
            "GET",
            "/api/ibe/hotels/by-guid/{hotelGuid}",
        )
        raw = resp.json()
        if isinstance(raw, list):
            raw = raw[0] if raw else {}
        if not isinstance(raw, Mapping):
            raise HelperError("invalid hotel profile response", code="INVALID_SCHEMA")
        notif_raw = raw.get("ibE_NotificationEmails") or raw.get("ibeNotificationEmails") or ""
        notif_emails = tuple(
            e.strip() for e in str(notif_raw).split(",") if e.strip()
        )
        profile = HotelProfile(
            hotel_id=int(raw.get("hotelID") or raw.get("hotelId") or ctx.hotel_id),
            hotel_guid=str(raw.get("hotelGUID") or raw.get("hotelGuid") or ctx.hotel_guid or ""),
            hotel_code=raw.get("hotelCode") or ctx.hotel_code,
            name=str(raw.get("hotelName") or raw.get("name") or ""),
            phone=raw.get("hotelPhone") or raw.get("phone"),
            email=raw.get("hotelEmail") or raw.get("email"),
            web=raw.get("hotelWeb") or raw.get("web"),
            address=raw.get("hotelAddress") or raw.get("address"),
            currency=str(raw.get("currencyCode") or raw.get("currency") or "USD"),
            child_age_min=int(raw.get("childAgeMin") or 0),
            child_age_max=int(raw.get("childAgeMax") or 12),
            publish_resident_rates=bool(raw.get("ibE_Publish_ResidentRates", True)),
            publish_non_resident_rates=bool(raw.get("ibE_Publish_NonResidentRates", True)),
            notification_emails=notif_emails,
        )
        client.static_cache.set_profile(ctx.hotel_id, ctx.session_id, profile)
        return HelperResult(
            data=profile,
            source="pms:/api/ibe/hotels/by-guid/{hotelGuid}",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(caller_id, Helper.HOTEL_PROFILE, _call)


# -- Helper 2: IBE config ----------------------------------------------------


async def get_ibe_config(
    client: PmsHelperClient, caller_id: str
) -> HelperResult[IbeConfig]:
    """Helper 2: GET /api/ibeconfig/hotel/{hotelId} (list-or-dict -> cutoffDays)."""
    ctx = client.session()

    async def _call(_permit: Permit) -> HelperResult[IbeConfig]:
        resp = await client.send(
            Helper.IBE_CONFIG,
            "GET",
            "/api/ibeconfig/hotel/{hotelId}",
        )
        rows = _unwrap_list(resp.json())
        picked = next(
            (r for r in rows if int(r.get("hotelID") or r.get("hotelId") or ctx.hotel_id) == ctx.hotel_id),
            rows[0] if rows else {},
        )
        config = IbeConfig(
            hotel_id=ctx.hotel_id,
            cutoff_days=int(picked.get("cutoffDays") or 0),
            raw=dict(picked),
        )
        return HelperResult(
            data=config,
            source="pms:/api/ibeconfig/hotel/{hotelId}",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(caller_id, Helper.IBE_CONFIG, _call)


# -- Helper 3: Room types and images -----------------------------------------


async def get_room_types_and_images(
    client: PmsHelperClient, caller_id: str, *, is_cm_active: bool | None = None
) -> HelperResult[tuple[RoomType, ...]]:
    """Helper 3: GET room types + room type images in parallel (session-cached)."""
    ctx = client.session()
    cached = client.static_cache.get_room_types(ctx.hotel_id, ctx.session_id)
    if cached is not None:
        return HelperResult(
            data=cached,
            source="cache:session:room_types",
            fetched_at=datetime.now(tz=UTC),
            trace_id=ctx.trace_id,
        )

    async def _call(_permit: Permit) -> HelperResult[tuple[RoomType, ...]]:
        rt_params: dict[str, Any] = {}
        if is_cm_active is not None:
            rt_params["isCmActive"] = is_cm_active
        rt_resp, img_resp = await asyncio.gather(
            client.send(
                Helper.ROOM_TYPES,
                "GET",
                "/api/hotelroomtype/hotel/guid/{hotelGuid}",
                params=rt_params,
            ),
            client.send(
                Helper.ROOM_TYPES,
                "GET",
                "/api/hotelroomtypeimage/hotel/{hotelId}",
            ),
        )
        images_by_rt: dict[int, list[RoomTypeImage]] = {}
        for row in _unwrap_list(img_resp.json()):
            rt_id = row.get("hotelRoomTypeID") or row.get("roomTypeID") or row.get("roomTypeId")
            url = row.get("imageURL") or row.get("imageUrl") or row.get("url")
            if rt_id is None or not url:
                continue
            rt_int = int(rt_id)
            images_by_rt.setdefault(rt_int, []).append(
                RoomTypeImage(
                    image_id=row.get("hotelRoomTypeImageID") or row.get("id"),
                    room_type_id=rt_int,
                    url=str(url),
                    is_default=bool(row.get("isDefault", False)),
                )
            )

        room_types: list[RoomType] = []
        for row in _unwrap_list(rt_resp.json()):
            if row.get("finAct") is True:
                continue
            rt_id = int(row.get("hotelRoomTypeID") or row.get("roomTypeID") or row.get("id"))
            max_adults = int(row.get("maxAdult") or row.get("maxAdults") or row.get("adultSpace") or 2)
            max_children = int(row.get("maxChild") or row.get("maxChildren") or row.get("childSpace") or 0)
            max_occ = int(row.get("maxOccupancy") or (max_adults + max_children))
            room_types.append(
                RoomType(
                    room_type_id=rt_id,
                    name=str(row.get("roomType") or row.get("roomTypeName") or row.get("name") or ""),
                    description=row.get("description"),
                    max_adults=max_adults,
                    max_children=max_children,
                    max_occupancy=max_occ,
                    images=tuple(images_by_rt.get(rt_id, ())),
                )
            )
        result = tuple(room_types)
        client.static_cache.set_room_types(ctx.hotel_id, ctx.session_id, result)
        return HelperResult(
            data=result,
            source="pms:/api/hotelroomtype/hotel/guid/{hotelGuid}",
            fetched_at=rt_resp.fetched_at,
            trace_id=rt_resp.trace_id,
        )

    return await client.gate.run(caller_id, Helper.ROOM_TYPES, _call)


# -- Helper 4: Room availability ---------------------------------------------


async def get_room_availability(
    client: PmsHelperClient,
    caller_id: str,
    *,
    from_date: date | None = None,
    to_date: date | None = None,
) -> HelperResult[tuple[RoomAvailabilityRow, ...]]:
    """Helper 4: GET /api/ibe/room-type-availability?hotelId={hotelId} (always live)."""

    async def _call(_permit: Permit) -> HelperResult[tuple[RoomAvailabilityRow, ...]]:
        resp = await client.send(
            Helper.ROOM_AVAILABILITY,
            "GET",
            "/api/ibe/room-type-availability",
            inject_query=("hotelId",),
        )
        rows: list[RoomAvailabilityRow] = []
        for item in _unwrap_list(resp.json()):
            rt_id = item.get("roomTypeId") or item.get("roomTypeID") or item.get("hotelRoomTypeID")
            raw_date = item.get("date") or item.get("availDate")
            if rt_id is None or raw_date is None:
                continue
            row_date = _parse_date(raw_date)
            if from_date is not None and row_date < from_date:
                continue
            if to_date is not None and row_date >= to_date:
                continue
            rows.append(
                RoomAvailabilityRow(
                    room_type_id=int(rt_id),
                    date=row_date,
                    no_of_rooms=int(item.get("noOfRooms") or 0),
                    sold=int(item.get("sold") or 0),
                )
            )
        return HelperResult(
            data=tuple(rows),
            source="pms:/api/ibe/room-type-availability",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(caller_id, Helper.ROOM_AVAILABILITY, _call)


# -- Helper 5: Min stay ------------------------------------------------------


async def get_min_stay(
    client: PmsHelperClient,
    caller_id: str,
    *,
    room_type_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> HelperResult[tuple[MinStayRow, ...]]:
    """Helper 5: GET /api/minstay (always live)."""

    async def _call(_permit: Permit) -> HelperResult[tuple[MinStayRow, ...]]:
        params: dict[str, Any] = {}
        if room_type_id is not None:
            params["hotelRoomTypeId"] = room_type_id
        if from_date is not None:
            params["fromDate"] = from_date.isoformat()
        if to_date is not None:
            params["toDate"] = to_date.isoformat()
        resp = await client.send(
            Helper.MIN_STAY,
            "GET",
            "/api/minstay",
            params=params,
            inject_query=("hotelId",),
        )
        rows: list[MinStayRow] = []
        for item in _unwrap_list(resp.json()):
            rt_id = item.get("hotelRoomTypeId") or item.get("hotelRoomTypeID") or item.get("roomTypeId") or room_type_id
            raw_date = item.get("date") or item.get("stayDate") or item.get("fromDate")
            if rt_id is None or raw_date is None:
                continue
            rows.append(
                MinStayRow(
                    room_type_id=int(rt_id),
                    date=_parse_date(raw_date),
                    min_stay=int(item.get("minStay") or 1),
                )
            )
        return HelperResult(
            data=tuple(rows),
            source="pms:/api/minstay",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(caller_id, Helper.MIN_STAY, _call)


# -- Helper 6: Rate plans ----------------------------------------------------


async def get_rate_plans(
    client: PmsHelperClient,
    caller_id: str,
    *,
    is_cm_active: bool | None = None,
) -> HelperResult[tuple[RatePlan, ...]]:
    """Helper 6: GET /api/hotelrateplans/hotel/guid/{hotelGuid} (always live, D-117).

    Correctness rules (D-117):
    - Parse list-or-single dict response.
    - Skip plans where top-level `finAct` is True (ignore nested hotelMaster/hotelRoomType finAct).
    - Drop `hotelMaster` immediately before any model or log sees it.
    """

    async def _call(_permit: Permit) -> HelperResult[tuple[RatePlan, ...]]:
        params: dict[str, Any] = {}
        if is_cm_active is not None:
            params["isCmActive"] = is_cm_active
        resp = await client.send(
            Helper.RATE_PLANS,
            "GET",
            "/api/hotelrateplans/hotel/guid/{hotelGuid}",
            params=params,
        )
        plans: list[RatePlan] = []
        for raw_item in _unwrap_list(resp.json()):
            # Drop hotelMaster immediately (D-117: carries bank details & owner data).
            item = {k: v for k, v in raw_item.items() if k != "hotelMaster"}
            # Skip only when top-level finAct is True (D-117).
            if item.get("finAct") is True:
                continue
            rp_id = item.get("hotelRatePlanID") or item.get("ratePlanID") or item.get("id")
            if rp_id is None:
                continue
            rates_raw = item.get("hotelRates")
            hotel_rates = (
                tuple(dict(r) for r in rates_raw if isinstance(r, dict))
                if isinstance(rates_raw, list)
                else ()
            )
            plans.append(
                RatePlan(
                    rate_plan_id=int(rp_id),
                    title=str(item.get("title") or ""),
                    room_type_id=int(item.get("roomTypeID") or item.get("roomTypeId") or 0),
                    meal_plan_id=int(item.get("mealPlanID") or item.get("mealPlanId") or 0),
                    rate_code_id=int(item.get("rateCodeID") or item.get("rateCodeId") or 0),
                    currency_code=str(item.get("currencyCode") or "USD"),
                    child_rate=_dec(item.get("childRate"), "0"),
                    min_stay=int(item.get("minStay") or 1),
                    sell_mode=item.get("sellMode"),
                    rate_mode=item.get("rateMode"),
                    primary_occupancy=(
                        int(item["primaryOccupancy"])
                        if item.get("primaryOccupancy") is not None
                        else None
                    ),
                    increase_by=(
                        _dec(item["increaseBy"])
                        if item.get("increaseBy") is not None
                        else None
                    ),
                    decrease_by=(
                        _dec(item["decreaseBy"])
                        if item.get("decreaseBy") is not None
                        else None
                    ),
                    hotel_rates=hotel_rates,
                )
            )
        return HelperResult(
            data=tuple(plans),
            source="pms:/api/hotelrateplans/hotel/guid/{hotelGuid}",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(caller_id, Helper.RATE_PLANS, _call)


# -- Helper 7: Meal plans and countries --------------------------------------


async def get_meal_plans_and_countries(
    client: PmsHelperClient, caller_id: str
) -> HelperResult[dict[str, tuple[Any, ...]]]:
    """Helper 7: GET /api/mealplan (session-cached) + /api/country/countries-active-for-sale (TTL-cached)."""
    ctx = client.session()
    cached_meals = client.static_cache.get_meal_plans(ctx.hotel_id, ctx.session_id)
    cached_countries = client.country_cache.get()
    if cached_meals is not None and cached_countries is not None:
        return HelperResult(
            data={"meal_plans": cached_meals, "countries": cached_countries},
            source="cache:meal_plans_and_countries",
            fetched_at=datetime.now(tz=UTC),
            trace_id=ctx.trace_id,
        )

    async def _call(_permit: Permit) -> HelperResult[dict[str, tuple[Any, ...]]]:
        meals = cached_meals
        countries = cached_countries
        fetched_at = datetime.now(tz=UTC)
        trace_id = ctx.trace_id

        tasks = []
        need_meals = meals is None
        need_countries = countries is None
        if need_meals:
            tasks.append(client.send(Helper.MEAL_PLANS_AND_COUNTRIES, "GET", "/api/mealplan"))
        if need_countries:
            tasks.append(
                client.send(
                    Helper.MEAL_PLANS_AND_COUNTRIES,
                    "GET",
                    "/api/country/countries-active-for-sale",
                )
            )
        responses = await asyncio.gather(*tasks)
        idx = 0
        if need_meals:
            m_resp = responses[idx]
            idx += 1
            fetched_at = m_resp.fetched_at
            trace_id = m_resp.trace_id
            meals = tuple(
                MealPlan(
                    meal_plan_id=int(r.get("mealPlanID") or r.get("mealPlanId") or r.get("id")),
                    name=str(r.get("mealPlan") or r.get("name") or ""),
                    short_code=str(r.get("shortCode") or r.get("code") or ""),
                    breakfast=bool(r.get("breakfast", False)),
                    lunch=bool(r.get("lunch", False)),
                    dinner=bool(r.get("dinner", False)),
                )
                for r in _unwrap_list(m_resp.json())
            )
            client.static_cache.set_meal_plans(ctx.hotel_id, ctx.session_id, meals)
        if need_countries:
            c_resp = responses[idx]
            fetched_at = c_resp.fetched_at
            trace_id = c_resp.trace_id
            countries = tuple(
                CountryInfo(
                    country_id=int(r.get("countryId") or r.get("countryID") or r.get("id") or 0),
                    country=str(r.get("country") or r.get("countryName") or ""),
                    dial_code=str(r.get("dialCode") or ""),
                    flag_code=str(r.get("flagCode") or ""),
                )
                for r in _unwrap_list(c_resp.json())
            )
            client.country_cache.set(countries)

        return HelperResult(
            data={"meal_plans": meals or (), "countries": countries or ()},
            source="pms:/api/mealplan,/api/country/countries-active-for-sale",
            fetched_at=fetched_at,
            trace_id=trace_id,
        )

    return await client.gate.run(caller_id, Helper.MEAL_PLANS_AND_COUNTRIES, _call)


# -- Helper 8: Calculate rate ------------------------------------------------


async def calculate_rate(
    client: PmsHelperClient,
    caller_id: str,
    *,
    rate_plan_id: int,
    room_type_id: int,
    meal_plan_id: int,
    currency_code: str,
    start_date: date,
    end_date: date,
    adults: int,
    children: int = 0,
    fallback_child_rate: Decimal | None = None,
) -> HelperResult[RateCalculation]:
    """Helper 8: GET /api/hotelrateplans/calculate-rate (always live, D-121).

    D-121 rules:
    - `paxCount` is adults only (free children not sent; guests above childAgeMax counted as adults).
    - Each night: adult price from `rate`, child amount from `childTotal` if > 0 else `childRate * children`.
    - If children > 0 and a night has childRate <= 0 and childTotal <= 0, mark unquotable.
    """
    ctx = client.session()

    async def _call(_permit: Permit) -> HelperResult[RateCalculation]:
        resp = await client.send(
            Helper.CALCULATE_RATE,
            "GET",
            "/api/hotelrateplans/calculate-rate",
            params={
                "ratePlanId": rate_plan_id,
                "currencyCode": currency_code,
                "mealPlanId": meal_plan_id,
                "roomTypeId": room_type_id,
                "startDate": start_date.isoformat(),
                "endDate": end_date.isoformat(),
                "paxCount": adults,
            },
            inject_query=("hotelId",),
        )
        raw = resp.json()
        if not isinstance(raw, Mapping):
            raise HelperError("invalid calculate-rate response", code="INVALID_SCHEMA")

        daily_raw = raw.get("dailyRates") or []
        daily_rows: list[DailyRateBreakdown] = []
        total = Decimal("0")
        unquotable_reason: str | None = None

        for idx, d in enumerate(daily_raw):
            if not isinstance(d, Mapping):
                continue
            adult_rate = _dec(d.get("rate"), "0")
            night_child_rate = _dec(d.get("childRate"), "0")
            if night_child_rate <= 0 and fallback_child_rate is not None:
                night_child_rate = fallback_child_rate
            raw_child_total = _dec(d.get("childTotal"), "0")
            if children > 0:
                if raw_child_total > 0:
                    child_amount = raw_child_total
                elif night_child_rate > 0:
                    child_amount = night_child_rate * children
                else:
                    unquotable_reason = "CHILD_RATE_MISSING"
                    child_amount = Decimal("0")
            else:
                child_amount = Decimal("0")

            night_total = adult_rate + child_amount
            total += night_total
            row_date = (
                _parse_date(d["date"])
                if d.get("date") is not None
                else date.fromordinal(start_date.toordinal() + idx)
            )
            daily_rows.append(
                DailyRateBreakdown(
                    date=row_date,
                    adult_rate=adult_rate,
                    child_rate=night_child_rate,
                    child_amount=child_amount,
                    night_total=night_total,
                )
            )

        if not daily_rows and raw.get("totalRate") is not None and children == 0:
            total = _dec(raw.get("totalRate"), "0")
        elif not daily_rows and children > 0:
            unquotable_reason = "CHILD_RATE_MISSING"

        nights = max(1, (end_date - start_date).days)
        avg = (total / nights).quantize(Decimal("0.01"))
        calc = RateCalculation(
            hotel_id=ctx.hotel_id,
            rate_plan_id=rate_plan_id,
            room_type_id=room_type_id,
            meal_plan_id=meal_plan_id,
            currency_code=str(raw.get("currencyCode") or currency_code),
            adults=adults,
            children=children,
            total=total,
            average_nightly=avg,
            daily_rates=tuple(daily_rows),
            quotable=unquotable_reason is None,
            unquotable_reason=unquotable_reason,
        )
        prices = (
            (
                PriceObject(
                    amount=calc.total,
                    currency=calc.currency_code,
                    source="pms:/api/hotelrateplans/calculate-rate",
                    fetched_at=resp.fetched_at,
                    room_type_id=room_type_id,
                    rate_plan_id=rate_plan_id,
                    meal_plan_id=meal_plan_id,
                    nights=nights,
                ),
            )
            if calc.quotable
            else ()
        )
        return HelperResult(
            data=calc,
            source="pms:/api/hotelrateplans/calculate-rate",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
            prices=prices,
        )

    return await client.gate.run(caller_id, Helper.CALCULATE_RATE, _call)


# -- Helper 9: Packages ------------------------------------------------------


async def get_packages(
    client: PmsHelperClient, caller_id: str, *, package_type: int | None = None
) -> HelperResult[tuple[PackageInfo, ...]]:
    """Helper 9: GET /api/package?hotelId={hotelId}."""

    async def _call(_permit: Permit) -> HelperResult[tuple[PackageInfo, ...]]:
        params: dict[str, Any] = {}
        if package_type is not None:
            params["packageType"] = package_type
        resp = await client.send(
            Helper.PACKAGES,
            "GET",
            "/api/package",
            params=params,
            inject_query=("hotelId",),
        )
        packages: list[PackageInfo] = []
        prices: list[PriceObject] = []
        for item in _unwrap_list(resp.json()):
            if item.get("finAct") is True:
                continue
            pkg_id = int(item.get("packageID") or item.get("packageId") or item.get("id"))
            price = _dec(item.get("price") or item.get("amount"), "0")
            currency = str(item.get("currencyCode") or item.get("currency") or "USD")
            sales_acc = item.get("salesAccId") or item.get("salesAccID")
            packages.append(
                PackageInfo(
                    package_id=pkg_id,
                    name=str(item.get("packageName") or item.get("name") or ""),
                    price=price,
                    currency=currency,
                    sales_acc_id=int(sales_acc) if sales_acc is not None else None,
                    description=item.get("description"),
                )
            )
            prices.append(
                PriceObject(
                    amount=price,
                    currency=currency,
                    source="pms:/api/package",
                    fetched_at=resp.fetched_at,
                )
            )
        return HelperResult(
            data=tuple(packages),
            source="pms:/api/package",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
            prices=tuple(prices),
        )

    return await client.gate.run(caller_id, Helper.PACKAGES, _call)


# -- Helper 10: Exchange rate ------------------------------------------------


async def get_exchange_rate(
    client: PmsHelperClient,
    caller_id: str,
    *,
    base_currency: str,
    target_currency: str,
) -> HelperResult[Decimal]:
    """Helper 10: GET /api/currency/exchange-rate."""

    async def _call(_permit: Permit) -> HelperResult[Decimal]:
        resp = await client.send(
            Helper.EXCHANGE_RATE,
            "GET",
            "/api/currency/exchange-rate",
            params={
                "baseCurrency": base_currency,
                "targetCurrency": target_currency,
            },
            inject_query=("hotelId",),
        )
        raw = resp.json()
        if isinstance(raw, Mapping):
            val = raw.get("exchangeRate") or raw.get("rate") or raw.get("value")
        else:
            val = raw
        if val is None:
            raise HelperError("exchange rate missing in PMS response", code="INVALID_SCHEMA")
        return HelperResult(
            data=_dec(val),
            source="pms:/api/currency/exchange-rate",
            fetched_at=resp.fetched_at,
            trace_id=resp.trace_id,
        )

    return await client.gate.run(caller_id, Helper.EXCHANGE_RATE, _call)


# -- Helper 14: Search hotel documents (RAG) ---------------------------------


async def search_hotel_documents(
    client: PmsHelperClient,
    caller_id: str,
    *,
    query: str,
    language: str = "en",
) -> HelperResult[tuple[dict[str, Any], ...]]:
    """Helper 14: Platform RAG search (not PMS)."""
    ctx = client.session()

    async def _call(_permit: Permit) -> HelperResult[tuple[dict[str, Any], ...]]:
        if client.rag_search is None:
            snippets: list[dict[str, Any]] = []
        else:
            snippets = await client.rag_search(ctx.hotel_id, query, language)
        return HelperResult(
            data=tuple(snippets),
            source="rag:weaviate",
            fetched_at=datetime.now(tz=UTC),
            trace_id=ctx.trace_id,
        )

    return await client.gate.run(caller_id, Helper.SEARCH_DOCUMENTS, _call)


# -- Helper 17: Check stay candidate (code-only) -----------------------------


async def check_stay_candidate(
    client: PmsHelperClient,
    caller_id: str,
    *,
    message_id: str,
    candidates: Sequence[CandidateCheckInput],
) -> HelperResult[tuple[CandidateCheckResult, ...]]:
    """Helper 17: Code-only candidate check enforcing ActionGate search budget (BL-09)."""
    ctx = client.session()
    candidate_dicts = [
        {
            "id": c.candidate_id,
            "room_type_id": c.room_type_id,
            "check_in": c.check_in.isoformat(),
            "check_out": c.check_out.isoformat(),
            "adults": c.adults,
            "child_ages": list(c.child_ages),
        }
        for c in candidates
    ]
    authorized = await client.gate.authorize_search(
        caller_id, message_id, candidate_dicts
    )
    if not authorized:
        return HelperResult(
            data=(),
            source="code:check_stay_candidate",
            fetched_at=datetime.now(tz=UTC),
            trace_id=ctx.trace_id,
        )

    with client.gate.registry.running(caller_id):
        profile_res, rt_res, avail_res, rp_res = await asyncio.gather(
            get_hotel_profile(client, caller_id),
            get_room_types_and_images(client, caller_id),
            get_room_availability(client, caller_id),
            get_rate_plans(client, caller_id),
        )
        profile = profile_res.data
        room_types = {rt.room_type_id: rt for rt in rt_res.data}
        avail_map: dict[tuple[int, date], int] = {
            (row.room_type_id, row.date): row.free_rooms
            for row in avail_res.data
        }

        results: list[CandidateCheckResult] = []
        prices: list[PriceObject] = []

        for cand in candidates:
            if cand.candidate_id not in {
                str(v.get("id") or k) for k, v in authorized.items()
            }:
                continue
            failures: list[str] = []
            nights = (cand.check_out - cand.check_in).days
            if nights <= 0:
                failures.append("INVALID_DATES")
            rt = room_types.get(cand.room_type_id)
            if rt is None:
                failures.append("UNKNOWN_ROOM_TYPE")

            effective_adults = cand.adults + sum(
                1 for age in cand.child_ages if age > profile.child_age_max
            )
            paid_children = sum(
                1
                for age in cand.child_ages
                if profile.child_age_min <= age <= profile.child_age_max
            )

            if rt is not None:
                if effective_adults > rt.max_adults:
                    failures.append("ADULT_CAPACITY_EXCEEDED")
                if paid_children > rt.max_children:
                    failures.append("CHILD_CAPACITY_EXCEEDED")
                if effective_adults + paid_children > rt.max_occupancy:
                    failures.append("OCCUPANCY_EXCEEDED")

            if nights > 0:
                stay_dates = [
                    date.fromordinal(cand.check_in.toordinal() + i)
                    for i in range(nights)
                ]
                if any(avail_map.get((cand.room_type_id, d), 0) <= 0 for d in stay_dates):
                    failures.append("NO_AVAILABILITY")

                min_stay_res = await get_min_stay(
                    client,
                    caller_id,
                    room_type_id=cand.room_type_id,
                    from_date=cand.check_in,
                    to_date=cand.check_out,
                )
                req_min = max((r.min_stay for r in min_stay_res.data), default=1)
                if nights < req_min:
                    failures.append("MIN_STAY_NOT_MET")

            eligible_plans = [
                rp
                for rp in rp_res.data
                if rp.room_type_id == cand.room_type_id
                and (cand.meal_plan_id is None or rp.meal_plan_id == cand.meal_plan_id)
                and (cand.rate_plan_id is None or rp.rate_plan_id == cand.rate_plan_id)
                and nights >= rp.min_stay
            ]
            if not eligible_plans:
                failures.append("NO_ELIGIBLE_RATE_PLAN")

            if failures:
                results.append(
                    CandidateCheckResult(
                        candidate_id=cand.candidate_id,
                        passed=False,
                        failure_codes=tuple(failures),
                        change_summary=cand.change_summary,
                    )
                )
                continue

            best_calc: RateCalculation | None = None
            best_price: PriceObject | None = None
            for rp in eligible_plans:
                calc_res = await calculate_rate(
                    client,
                    caller_id,
                    rate_plan_id=rp.rate_plan_id,
                    room_type_id=cand.room_type_id,
                    meal_plan_id=rp.meal_plan_id,
                    currency_code=rp.currency_code or profile.currency,
                    start_date=cand.check_in,
                    end_date=cand.check_out,
                    adults=effective_adults,
                    children=paid_children,
                    fallback_child_rate=rp.child_rate,
                )
                if not calc_res.data.quotable:
                    continue
                if best_calc is None or calc_res.data.total < best_calc.total:
                    best_calc = calc_res.data
                    best_price = calc_res.prices[0] if calc_res.prices else None

            if best_calc is None or best_price is None:
                results.append(
                    CandidateCheckResult(
                        candidate_id=cand.candidate_id,
                        passed=False,
                        failure_codes=("UNQUOTABLE_RATE",),
                        change_summary=cand.change_summary,
                    )
                )
            else:
                prices.append(best_price)
                results.append(
                    CandidateCheckResult(
                        candidate_id=cand.candidate_id,
                        passed=True,
                        failure_codes=(),
                        change_summary=cand.change_summary,
                        rate_plan_id=best_calc.rate_plan_id,
                        meal_plan_id=best_calc.meal_plan_id,
                        price=best_price,
                    )
                )

    return HelperResult(
        data=tuple(results),
        source="code:check_stay_candidate",
        fetched_at=datetime.now(tz=UTC),
        trace_id=ctx.trace_id,
        prices=tuple(prices),
    )
