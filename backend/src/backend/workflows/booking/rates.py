"""Pure rate plan filtering, meal-plan linked views, pricing display, and upsell conversion (BL-05..BL-07, BL-10)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from backend.helpers.models import (
    MealPlan,
    MinStayRow,
    PackageInfo,
    RateCalculation,
    RatePlan,
    RoomType,
)
from backend.workflows.booking.dates import iter_stay_nights, required_min_stay_for_dates
from backend.workflows.booking.residency import ResidencyStatus


@dataclass(frozen=True, slots=True)
class ParsedRatePlanTitle:
    residency: ResidencyStatus
    segments: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RatePlanEligibility:
    eligible: bool
    rate_plan_id: int
    residency: ResidencyStatus | None
    failure_codes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RoomTypeOfferGroup:
    room_type: RoomType
    meal_plans: tuple[MealPlan, ...]
    rate_plans: tuple[RatePlan, ...]


@dataclass(frozen=True, slots=True)
class MealPlanOfferGroup:
    meal_plan: MealPlan
    room_types: tuple[RoomType, ...]
    rate_plans: tuple[RatePlan, ...]


@dataclass(frozen=True, slots=True)
class LinkedOfferViews:
    by_room_type: tuple[RoomTypeOfferGroup, ...]
    by_meal_plan: tuple[MealPlanOfferGroup, ...]


@dataclass(frozen=True, slots=True)
class RateDisplay:
    rate_plan_id: int
    room_type_id: int
    meal_plan_id: int
    currency_code: str
    nights: int
    total: Decimal
    average_nightly: Decimal
    has_children: bool
    child_total: Decimal
    includes_taxes_and_fees: bool
    hotel_policy_text: str | None = None


@dataclass(frozen=True, slots=True)
class UpsellPriceDisplay:
    package_id: int
    name: str
    original_amount: Decimal
    original_currency: str
    converted_amount: Decimal
    hotel_currency: str
    converted: bool


def parse_rate_plan_title(title: str) -> ParsedRatePlanTitle | None:
    """Parse rate plan title format (BL-05, D-11).

    - Resident plan: first segment == 'Resident' and second == 'IBE'
    - Non-resident plan: first segment == 'IBE'
    - Any other title is hidden (returns None).
    """
    segments = tuple(seg.strip() for seg in title.split(" - "))
    if len(segments) >= 2 and segments[0] == "Resident" and segments[1] == "IBE":
        return ParsedRatePlanTitle(residency=ResidencyStatus.RESIDENT, segments=segments)
    if segments and segments[0] == "IBE":
        return ParsedRatePlanTitle(residency=ResidencyStatus.NON_RESIDENT, segments=segments)
    return None


def _rate_date_from_entry(entry: Mapping[str, Any]) -> date | None:
    raw = entry.get("rateDate") or entry.get("date")
    if raw is None:
        return None
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    try:
        return date.fromisoformat(str(raw).strip()[:10])
    except ValueError:
        return None


def _plan_covers_nights(plan: RatePlan, check_in: date, check_out: date) -> bool:
    nights = iter_stay_nights(check_in, check_out)
    if not nights or not plan.hotel_rates:
        return False
    covered: set[date] = set()
    for entry in plan.hotel_rates:
        d = _rate_date_from_entry(entry)
        if d is not None:
            covered.add(d)
    return all(night in covered for night in nights)


def is_rate_plan_eligible(
    plan: RatePlan,
    *,
    residency: ResidencyStatus,
    hotel_currency: str,
    check_in: date,
    check_out: date,
    min_stay_rows: Sequence[MinStayRow] = (),
    is_active: bool = True,
) -> RatePlanEligibility:
    """Check all 6 eligibility rules for a rate plan (BL-05)."""
    failures: list[str] = []
    parsed = parse_rate_plan_title(plan.title)
    if parsed is None:
        failures.append("INVALID_TITLE_FORMAT")
    elif parsed.residency is not residency:
        failures.append("RESIDENCY_MISMATCH")

    if not is_active:
        failures.append("INACTIVE_PLAN")

    if plan.currency_code.strip().upper() != hotel_currency.strip().upper():
        failures.append("CURRENCY_MISMATCH")

    nights = (check_out - check_in).days
    if nights <= 0 or not _plan_covers_nights(plan, check_in, check_out):
        failures.append("MISSING_NIGHT_RATES")

    required_min = required_min_stay_for_dates(
        check_in,
        check_out,
        min_stay_rows,
        room_type_id=plan.room_type_id,
        plan_min_stay=plan.min_stay,
    )
    if nights < required_min:
        failures.append("MIN_STAY_NOT_MET")

    return RatePlanEligibility(
        eligible=not failures,
        rate_plan_id=plan.rate_plan_id,
        residency=parsed.residency if parsed is not None else None,
        failure_codes=tuple(failures),
    )


def filter_eligible_rate_plans(
    plans: Sequence[RatePlan],
    *,
    residency: ResidencyStatus,
    hotel_currency: str,
    check_in: date,
    check_out: date,
    min_stay_rows: Sequence[MinStayRow] = (),
    allowed_room_type_ids: Sequence[int] | None = None,
) -> tuple[RatePlan, ...]:
    allowed_set = set(allowed_room_type_ids) if allowed_room_type_ids is not None else None
    result: list[RatePlan] = []
    for plan in plans:
        if allowed_set is not None and plan.room_type_id not in allowed_set:
            continue
        check = is_rate_plan_eligible(
            plan,
            residency=residency,
            hotel_currency=hotel_currency,
            check_in=check_in,
            check_out=check_out,
            min_stay_rows=min_stay_rows,
        )
        if check.eligible:
            result.append(plan)
    return tuple(result)


def build_linked_views(
    eligible_plans: Sequence[RatePlan],
    room_types: Mapping[int, RoomType],
    meal_plans: Mapping[int, MealPlan],
) -> LinkedOfferViews:
    """Build the two linked views (room-type-first and meal-plan-first) (BL-06)."""
    plans_by_rt: dict[int, list[RatePlan]] = {}
    plans_by_mp: dict[int, list[RatePlan]] = {}

    for plan in eligible_plans:
        if plan.room_type_id not in room_types or plan.meal_plan_id not in meal_plans:
            continue
        plans_by_rt.setdefault(plan.room_type_id, []).append(plan)
        plans_by_mp.setdefault(plan.meal_plan_id, []).append(plan)

    rt_groups: list[RoomTypeOfferGroup] = []
    for rt_id, plans in plans_by_rt.items():
        seen_mps: dict[int, MealPlan] = {}
        for p in plans:
            seen_mps.setdefault(p.meal_plan_id, meal_plans[p.meal_plan_id])
        rt_groups.append(
            RoomTypeOfferGroup(
                room_type=room_types[rt_id],
                meal_plans=tuple(seen_mps.values()),
                rate_plans=tuple(plans),
            )
        )

    mp_groups: list[MealPlanOfferGroup] = []
    for mp_id, plans in plans_by_mp.items():
        seen_rts: dict[int, RoomType] = {}
        for p in plans:
            seen_rts.setdefault(p.room_type_id, room_types[p.room_type_id])
        mp_groups.append(
            MealPlanOfferGroup(
                meal_plan=meal_plans[mp_id],
                room_types=tuple(seen_rts.values()),
                rate_plans=tuple(plans),
            )
        )

    return LinkedOfferViews(
        by_room_type=tuple(rt_groups),
        by_meal_plan=tuple(mp_groups),
    )


def format_rate_display(
    calc: RateCalculation,
    *,
    hotel_policy_text: str | None = None,
) -> RateDisplay:
    """Build display structure from live calculate-rate output (BL-07, D-97, D-111)."""
    child_total = sum(
        (day.child_amount for day in calc.daily_rates),
        Decimal("0"),
    )
    return RateDisplay(
        rate_plan_id=calc.rate_plan_id,
        room_type_id=calc.room_type_id,
        meal_plan_id=calc.meal_plan_id,
        currency_code=calc.currency_code,
        nights=len(calc.daily_rates),
        total=calc.total,
        average_nightly=calc.average_nightly,
        has_children=calc.children > 0,
        child_total=child_total,
        includes_taxes_and_fees=True,
        hotel_policy_text=hotel_policy_text,
    )


def convert_upsell_price(
    package: PackageInfo,
    *,
    hotel_currency: str,
    exchange_rate: Decimal | None = None,
) -> UpsellPriceDisplay:
    """Convert upsell package price to hotel currency when currencies differ (BL-10)."""
    pkg_curr = package.currency.strip().upper()
    target_curr = hotel_currency.strip().upper()
    if pkg_curr == target_curr:
        return UpsellPriceDisplay(
            package_id=package.package_id,
            name=package.name,
            original_amount=package.price,
            original_currency=pkg_curr,
            converted_amount=package.price,
            hotel_currency=target_curr,
            converted=False,
        )
    if exchange_rate is None or exchange_rate <= Decimal("0"):
        raise ValueError(
            f"exchange_rate > 0 required to convert {pkg_curr} to {target_curr}"
        )
    converted = (package.price * exchange_rate).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return UpsellPriceDisplay(
        package_id=package.package_id,
        name=package.name,
        original_amount=package.price,
        original_currency=pkg_curr,
        converted_amount=converted,
        hotel_currency=target_curr,
        converted=True,
    )
