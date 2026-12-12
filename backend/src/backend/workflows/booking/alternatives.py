"""Pure alternatives search, Helper 17 hard-rule validation, and budget safeguards (BL-08, BL-09, D-84, P-24..P-26)."""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
import hashlib
import json
import time

from backend.helpers.models import (
    HotelProfile,
    MinStayRow,
    RateCalculation,
    RatePlan,
    RoomAvailabilityRow,
    RoomType,
)
from backend.workflows.booking.capacity import check_room_capacity, classify_guests, min_free_rooms
from backend.workflows.booking.dates import iter_stay_nights, validate_dates
from backend.workflows.booking.rates import filter_eligible_rate_plans
from backend.workflows.booking.residency import ResidencyStatus

MAX_ROOMS_PER_CANDIDATE = 5
DEFAULT_DATE_WINDOW_DAYS = 3
PREFERRED_DATE_WINDOW_DAYS = 14
MAX_AGENT_STEPS = 8
MAX_CHECK_CALLS_PER_MESSAGE = 3
MAX_CANDIDATES_PER_CALL = 5
MAX_CANDIDATES_PER_MESSAGE = 12
MAX_CANDIDATES_PER_SESSION = 30
SEARCH_DEADLINE_SECONDS = 4.0
MAX_ALTERNATIVES_SHOWN = 3


class ShortfallReason(StrEnum):
    DATES_BLOCKED = "DATES_BLOCKED"
    SOLD_OUT = "SOLD_OUT"
    OVER_CAPACITY = "OVER_CAPACITY"
    ROOM_COUNT = "ROOM_COUNT"
    ROOM_TYPE_UNAVAILABLE = "ROOM_TYPE_UNAVAILABLE"
    GUEST_DISLIKES = "GUEST_DISLIKES"
    PREFERRED_DATES = "PREFERRED_DATES"


class AlternativeFailureCode(StrEnum):
    DATE_INVALID = "DATE_INVALID"
    MIN_STAY = "MIN_STAY"
    NOT_FREE = "NOT_FREE"
    OVER_CAPACITY = "OVER_CAPACITY"
    NO_ELIGIBLE_RATE = "NO_ELIGIBLE_RATE"
    OUTSIDE_WINDOW = "OUTSIDE_WINDOW"
    FEWER_NIGHTS = "FEWER_NIGHTS"
    SPLIT_STAY = "SPLIT_STAY"
    GUESTS_CHANGED = "GUESTS_CHANGED"
    PREFERENCE_NOT_MET = "PREFERENCE_NOT_MET"
    TOO_MANY_ROOMS = "TOO_MANY_ROOMS"
    DUPLICATE = "DUPLICATE"
    BUDGET = "BUDGET"
    UNQUOTABLE = "UNQUOTABLE"


class SearchStopReason(StrEnum):
    ENOUGH = "ENOUGH"
    BUDGET_CHECKS = "BUDGET_CHECKS"
    BUDGET_CANDIDATES = "BUDGET_CANDIDATES"
    BUDGET_STEPS = "BUDGET_STEPS"
    DEADLINE = "DEADLINE"
    PMS_UNAVAILABLE = "PMS_UNAVAILABLE"
    NONE_VALID = "NONE_VALID"


@dataclass(frozen=True, slots=True)
class AlternativePreference:
    room_type_id: int | None = None
    meal_plan_id: int | None = None
    rate_plan_id: int | None = None


@dataclass(frozen=True, slots=True)
class OriginalStayRequest:
    check_in: date
    check_out: date
    adults: int
    child_ages: tuple[int, ...] = ()
    residency: ResidencyStatus = ResidencyStatus.NON_RESIDENT
    rooms_requested: int = 1
    shortfalls: tuple[ShortfallReason, ...] = ()
    preference: AlternativePreference | None = None

    @property
    def nights(self) -> int:
        return max(0, (self.check_out - self.check_in).days)

    @property
    def is_preferred_dates_search(self) -> bool:
        return ShortfallReason.PREFERRED_DATES in self.shortfalls


@dataclass(frozen=True, slots=True)
class CandidateRoom:
    room_type_id: int
    adults: int
    child_ages: tuple[int, ...] = ()
    meal_plan_id: int | None = None
    rate_plan_id: int | None = None


@dataclass(frozen=True, slots=True)
class AlternativeCandidate:
    check_in: date
    check_out: date
    rooms: tuple[CandidateRoom, ...]
    is_split_stay: bool = False
    preference: AlternativePreference | None = None

    def canonical_id(self) -> str:
        """Deterministic ID from rooms and dates only (BL-09)."""
        rooms_key = sorted(
            json.dumps(
                [
                    room.room_type_id,
                    room.adults,
                    sorted(room.child_ages),
                    room.meal_plan_id,
                    room.rate_plan_id,
                ]
            )
            for room in self.rooms
        )
        payload = json.dumps([self.check_in.isoformat(), self.check_out.isoformat(), rooms_key])
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class SearchSpaceSnapshot:
    snapshot_at: datetime
    window_start: date
    window_end: date
    free_rooms_grid: Mapping[tuple[int, date], int]
    min_stay_grid: Mapping[tuple[int, date], int]
    room_capacities: Mapping[int, tuple[int, int, int]]


@dataclass(frozen=True, slots=True)
class ChangeSummary:
    days_moved: int
    rooms_added: int
    room_types_changed: bool
    summary_text: str


@dataclass(frozen=True, slots=True)
class RoomPriceQuote:
    room_index: int
    room_type_id: int
    rate_plan_id: int
    meal_plan_id: int
    total: Decimal
    average_nightly: Decimal
    currency: str


@dataclass(frozen=True, slots=True)
class EvaluatedCandidate:
    candidate_id: str
    candidate: AlternativeCandidate
    passed: bool
    failure_codes: tuple[AlternativeFailureCode, ...]
    change_summary: ChangeSummary
    snapshot_at: datetime
    room_quotes: tuple[RoomPriceQuote, ...] = ()
    total_price: Decimal | None = None
    currency: str | None = None
    failed_nights: tuple[date, ...] = ()
    failed_room_indices: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class SearchWindowSummary:
    window_start: date
    window_end: date
    room_type_ids_checked: tuple[int, ...]
    levers_tried: tuple[str, ...]

    def guest_range_text(self, *, preferred_dates: bool = False) -> str:
        if preferred_dates:
            return f"arrivals from {self.window_start.isoformat()} to {self.window_end.isoformat()}"
        return f"{self.window_start.isoformat()} to {self.window_end.isoformat()}"


@dataclass(slots=True)
class SearchBudgetTracker:
    """Deterministic budget and deadline tracker for one message and session (BL-09)."""

    session_candidates_used: int = 0
    clock: Callable[[], float] = time.monotonic
    agent_steps: int = 0
    check_calls: int = 0
    checked_ids: set[str] = field(default_factory=set)
    started_at: float | None = None
    stop_reason: SearchStopReason | None = None

    def preflight_problem(self, batch_size: int, fresh_count: int) -> SearchStopReason | None:
        if (
            self.started_at is not None
            and self.clock() - self.started_at >= SEARCH_DEADLINE_SECONDS
        ):
            self.stop_reason = SearchStopReason.DEADLINE
            return self.stop_reason
        if self.agent_steps >= MAX_AGENT_STEPS:
            self.stop_reason = SearchStopReason.BUDGET_STEPS
            return self.stop_reason
        if self.check_calls >= MAX_CHECK_CALLS_PER_MESSAGE:
            self.stop_reason = SearchStopReason.BUDGET_CHECKS
            return self.stop_reason
        if batch_size > MAX_CANDIDATES_PER_CALL:
            self.stop_reason = SearchStopReason.BUDGET_CANDIDATES
            return self.stop_reason
        if len(self.checked_ids) + fresh_count > MAX_CANDIDATES_PER_MESSAGE:
            self.stop_reason = SearchStopReason.BUDGET_CANDIDATES
            return self.stop_reason
        if self.session_candidates_used + fresh_count > MAX_CANDIDATES_PER_SESSION:
            self.stop_reason = SearchStopReason.BUDGET_CANDIDATES
            return self.stop_reason
        return None

    def charge(self, fresh_ids: Sequence[str]) -> None:
        if self.started_at is None:
            self.started_at = self.clock()
        self.agent_steps += 1
        self.check_calls += 1
        self.checked_ids.update(fresh_ids)
        self.session_candidates_used += len(fresh_ids)


def prepare_search_space(
    *,
    original: OriginalStayRequest,
    room_types: Sequence[RoomType],
    availability_rows: Sequence[RoomAvailabilityRow],
    min_stay_rows: Sequence[MinStayRow],
    snapshot_at: datetime | None = None,
) -> SearchSpaceSnapshot:
    """Build compact per-message availability/capacity grid for BL-08."""
    if original.is_preferred_dates_search:
        win_start = original.check_in
        win_end = original.check_in + timedelta(days=PREFERRED_DATE_WINDOW_DAYS + original.nights)
    else:
        win_start = original.check_in - timedelta(days=DEFAULT_DATE_WINDOW_DAYS)
        win_end = original.check_out + timedelta(days=DEFAULT_DATE_WINDOW_DAYS)

    free_grid: dict[tuple[int, date], int] = {
        (row.room_type_id, row.date): row.free_rooms
        for row in availability_rows
        if win_start <= row.date < win_end
    }
    min_grid: dict[tuple[int, date], int] = {
        (row.room_type_id, row.date): row.min_stay
        for row in min_stay_rows
        if win_start <= row.date < win_end
    }
    capacities = {
        rt.room_type_id: (rt.max_adults, rt.max_children, rt.max_occupancy)
        for rt in room_types
    }
    return SearchSpaceSnapshot(
        snapshot_at=snapshot_at or datetime.now(tz=UTC),
        window_start=win_start,
        window_end=win_end,
        free_rooms_grid=free_grid,
        min_stay_grid=min_grid,
        room_capacities=capacities,
    )


def _compute_change_summary(
    original: OriginalStayRequest,
    candidate: AlternativeCandidate,
) -> ChangeSummary:
    days_moved = (candidate.check_in - original.check_in).days
    rooms_added = len(candidate.rooms) - original.rooms_requested
    orig_pref_rt = original.preference.room_type_id if original.preference else None
    room_types_changed = (
        orig_pref_rt is not None
        and any(r.room_type_id != orig_pref_rt for r in candidate.rooms)
    ) or len({r.room_type_id for r in candidate.rooms}) > 1

    parts: list[str] = []
    if days_moved != 0:
        direction = "later" if days_moved > 0 else "earlier"
        parts.append(f"Dates moved {abs(days_moved)} day(s) {direction}")
    if rooms_added > 0:
        parts.append(f"{len(candidate.rooms)} rooms ({rooms_added} added)")
    elif len(candidate.rooms) > 1:
        parts.append(f"{len(candidate.rooms)} rooms")
    if room_types_changed:
        parts.append("Alternative room type(s)")
    if not parts:
        parts.append("Same dates and room count")

    return ChangeSummary(
        days_moved=days_moved,
        rooms_added=rooms_added,
        room_types_changed=room_types_changed,
        summary_text="; ".join(parts),
    )


def validate_candidate(
    candidate: AlternativeCandidate,
    *,
    original: OriginalStayRequest,
    profile: HotelProfile,
    hotel_date: date,
    cutoff_days: int,
    room_types: Mapping[int, RoomType],
    availability_rows: Sequence[RoomAvailabilityRow],
    min_stay_rows: Sequence[MinStayRow],
    rate_plans: Sequence[RatePlan],
    seen_ids: set[str],
    snapshot_at: datetime | None = None,
    price_lookup: Callable[[RatePlan, CandidateRoom, date, date], RateCalculation | None] | None = None,
) -> EvaluatedCandidate:
    """Enforce every hard rule in Helper 17 (BL-08, BL-09, D-84)."""
    cand_id = candidate.canonical_id()
    snap_time = snapshot_at or datetime.now(tz=UTC)
    change_summary = _compute_change_summary(original, candidate)
    failures: list[AlternativeFailureCode] = []
    failed_nights: list[date] = []
    failed_room_indices: list[int] = []

    if cand_id in seen_ids:
        return EvaluatedCandidate(
            candidate_id=cand_id,
            candidate=candidate,
            passed=False,
            failure_codes=(AlternativeFailureCode.DUPLICATE,),
            change_summary=change_summary,
            snapshot_at=snap_time,
        )

    nights = (candidate.check_out - candidate.check_in).days
    date_check = validate_dates(
        candidate.check_in,
        candidate.check_out,
        hotel_date=hotel_date,
        cutoff_days=cutoff_days,
    )
    if not date_check.valid:
        failures.append(AlternativeFailureCode.DATE_INVALID)

    if nights > 0 and nights < original.nights:
        failures.append(AlternativeFailureCode.FEWER_NIGHTS)

    if candidate.is_split_stay:
        failures.append(AlternativeFailureCode.SPLIT_STAY)

    if not (1 <= len(candidate.rooms) <= MAX_ROOMS_PER_CANDIDATE):
        failures.append(AlternativeFailureCode.TOO_MANY_ROOMS)

    # Window check (BL-08 / D-84)
    day_shift = (candidate.check_in - original.check_in).days
    if original.is_preferred_dates_search:
        if day_shift < 0 or day_shift > PREFERRED_DATE_WINDOW_DAYS:
            failures.append(AlternativeFailureCode.OUTSIDE_WINDOW)
    else:
        if abs(day_shift) > DEFAULT_DATE_WINDOW_DAYS:
            failures.append(AlternativeFailureCode.OUTSIDE_WINDOW)

    # Guest invariance check (BL-08): total adults, child ages unchanged
    total_cand_adults = sum(r.adults for r in candidate.rooms)
    cand_child_ages = sorted(age for r in candidate.rooms for age in r.child_ages)
    orig_child_ages = sorted(original.child_ages)
    if total_cand_adults != original.adults or cand_child_ages != orig_child_ages:
        failures.append(AlternativeFailureCode.GUESTS_CHANGED)

    # Preferred combination check (D-84)
    pref = candidate.preference or original.preference
    if original.is_preferred_dates_search and pref is not None:
        for room in candidate.rooms:
            if pref.room_type_id is not None and room.room_type_id != pref.room_type_id:
                failures.append(AlternativeFailureCode.PREFERENCE_NOT_MET)
                break
            if pref.meal_plan_id is not None and room.meal_plan_id not in (None, pref.meal_plan_id):
                failures.append(AlternativeFailureCode.PREFERENCE_NOT_MET)
                break
            if pref.rate_plan_id is not None and room.rate_plan_id not in (None, pref.rate_plan_id):
                failures.append(AlternativeFailureCode.PREFERENCE_NOT_MET)
                break

    # Aggregate room counts per room_type_id for availability check
    rt_counts = Counter(r.room_type_id for r in candidate.rooms)
    stay_nights = iter_stay_nights(candidate.check_in, candidate.check_out)
    for rt_id, needed in rt_counts.items():
        if rt_id not in room_types:
            failures.append(AlternativeFailureCode.NOT_FREE)
            continue
        if stay_nights:
            min_free = min_free_rooms(rt_id, candidate.check_in, candidate.check_out, availability_rows)
            if min_free < needed:
                if AlternativeFailureCode.NOT_FREE not in failures:
                    failures.append(AlternativeFailureCode.NOT_FREE)
                for n_date in stay_nights:
                    if min_free_rooms(
                        rt_id,
                        n_date,
                        n_date + timedelta(days=1),
                        availability_rows,
                    ) < needed:
                        failed_nights.append(n_date)

    # Per-room capacity, min-stay, and eligible rate plan checks
    chosen_plans: list[tuple[int, CandidateRoom, RatePlan]] = []
    for idx, room in enumerate(candidate.rooms):
        rt = room_types.get(room.room_type_id)
        if rt is None:
            continue
        guests = classify_guests(
            room.adults,
            room.child_ages,
            child_age_min=profile.child_age_min,
            child_age_max=profile.child_age_max,
        )
        cap = check_room_capacity(rt, guests)
        if not cap.fits:
            if AlternativeFailureCode.OVER_CAPACITY not in failures:
                failures.append(AlternativeFailureCode.OVER_CAPACITY)
            failed_room_indices.append(idx)

        room_date_check = validate_dates(
            candidate.check_in,
            candidate.check_out,
            hotel_date=hotel_date,
            cutoff_days=cutoff_days,
            min_stay_rows=min_stay_rows,
            room_type_id=room.room_type_id,
        )
        if not room_date_check.valid and any(
            fc.value == "MIN_STAY_NOT_MET" for fc in room_date_check.failure_codes
        ):
            if AlternativeFailureCode.MIN_STAY not in failures:
                failures.append(AlternativeFailureCode.MIN_STAY)

        eligible = filter_eligible_rate_plans(
            rate_plans,
            residency=original.residency,
            hotel_currency=profile.currency,
            check_in=candidate.check_in,
            check_out=candidate.check_out,
            min_stay_rows=min_stay_rows,
            allowed_room_type_ids=(room.room_type_id,),
        )
        req_mp = room.meal_plan_id or (pref.meal_plan_id if (original.is_preferred_dates_search and pref) else None)
        req_rp = room.rate_plan_id or (pref.rate_plan_id if (original.is_preferred_dates_search and pref) else None)

        filtered = [
            p
            for p in eligible
            if (req_mp is None or p.meal_plan_id == req_mp)
            and (req_rp is None or p.rate_plan_id == req_rp)
        ]
        if not filtered:
            if AlternativeFailureCode.NO_ELIGIBLE_RATE not in failures:
                failures.append(AlternativeFailureCode.NO_ELIGIBLE_RATE)
        else:
            chosen_plans.append((idx, room, filtered[0]))

    if failures:
        return EvaluatedCandidate(
            candidate_id=cand_id,
            candidate=candidate,
            passed=False,
            failure_codes=tuple(failures),
            change_summary=change_summary,
            snapshot_at=snap_time,
            failed_nights=tuple(sorted(set(failed_nights))),
            failed_room_indices=tuple(failed_room_indices),
        )

    # Price calculation (live lookup or deterministic fallback from plan hotel_rates)
    quotes: list[RoomPriceQuote] = []
    total = Decimal("0")
    for idx, room, plan in chosen_plans:
        if price_lookup is not None:
            calc = price_lookup(plan, room, candidate.check_in, candidate.check_out)
            if calc is None or not calc.quotable:
                return EvaluatedCandidate(
                    candidate_id=cand_id,
                    candidate=candidate,
                    passed=False,
                    failure_codes=(AlternativeFailureCode.UNQUOTABLE,),
                    change_summary=change_summary,
                    snapshot_at=snap_time,
                )
            room_total = calc.total
            avg_nightly = calc.average_nightly
            curr = calc.currency_code
        else:
            room_total = Decimal("0")
            curr = plan.currency_code or profile.currency
            avg_nightly = Decimal("0")

        quotes.append(
            RoomPriceQuote(
                room_index=idx,
                room_type_id=room.room_type_id,
                rate_plan_id=plan.rate_plan_id,
                meal_plan_id=plan.meal_plan_id,
                total=room_total,
                average_nightly=avg_nightly,
                currency=curr,
            )
        )
        total += room_total

    return EvaluatedCandidate(
        candidate_id=cand_id,
        candidate=candidate,
        passed=True,
        failure_codes=(),
        change_summary=change_summary,
        snapshot_at=snap_time,
        room_quotes=tuple(quotes),
        total_price=total,
        currency=profile.currency,
    )


def select_alternatives_to_show(
    evaluated: Sequence[EvaluatedCandidate],
    *,
    max_show: int = MAX_ALTERNATIVES_SHOWN,
) -> tuple[EvaluatedCandidate, ...]:
    """Select up to 3 passed candidates, preferring diverse & smallest changes (BL-08, P-25)."""
    passed = [item for item in evaluated if item.passed]
    if not passed:
        return ()

    def _sort_key(item: EvaluatedCandidate) -> tuple[int, int, int, Decimal, str]:
        cs = item.change_summary
        return (
            abs(cs.days_moved),
            max(0, cs.rooms_added),
            1 if cs.room_types_changed else 0,
            item.total_price if item.total_price is not None else Decimal("0"),
            item.candidate_id,
        )

    ranked = sorted(passed, key=_sort_key)
    selected: list[EvaluatedCandidate] = []
    seen_shapes: set[tuple[int, int, bool]] = set()
    # First pass: prefer distinct kinds of change
    for item in ranked:
        shape = (
            item.change_summary.days_moved,
            item.change_summary.rooms_added,
            item.change_summary.room_types_changed,
        )
        if shape not in seen_shapes:
            seen_shapes.add(shape)
            selected.append(item)
            if len(selected) >= max_show:
                return tuple(selected)
    # Second pass: fill remaining slots up to max_show
    selected_ids = {s.candidate_id for s in selected}
    for item in ranked:
        if item.candidate_id not in selected_ids:
            selected.append(item)
            if len(selected) >= max_show:
                break
    return tuple(selected)


def _split_guests_across_rooms(
    adults: int,
    child_ages: tuple[int, ...],
    num_rooms: int,
) -> list[tuple[tuple[int, tuple[int, ...]], ...]]:
    """Deterministic guest partitioning across num_rooms (1..5), balancing adults & children."""
    if num_rooms <= 0 or adults < num_rooms:
        return []
    base_adults, extra_adults = divmod(adults, num_rooms)
    adult_counts = [
        base_adults + (1 if idx < extra_adults else 0)
        for idx in range(num_rooms)
    ]
    child_buckets: list[list[int]] = [[] for _ in range(num_rooms)]
    for idx, age in enumerate(sorted(child_ages)):
        child_buckets[idx % num_rooms].append(age)
    return [
        tuple((adult_counts[i], tuple(child_buckets[i])) for i in range(num_rooms))
    ]


def generate_candidate_pool(
    *,
    original: OriginalStayRequest,
    room_types: Sequence[RoomType],
    hotel_date: date,
    cutoff_days: int = 0,
) -> list[AlternativeCandidate]:
    """Deterministic candidate generator used for oracle/recall verification and fallback search."""
    candidates: list[AlternativeCandidate] = []
    nights = max(1, original.nights)
    earliest_arrival = hotel_date + timedelta(days=max(0, cutoff_days))

    if original.is_preferred_dates_search and original.preference is not None:
        pref = original.preference
        if pref.room_type_id is None:
            return []
        for shift in range(0, PREFERRED_DATE_WINDOW_DAYS + 1):
            ci = original.check_in + timedelta(days=shift)
            if ci < earliest_arrival:
                continue
            co = ci + timedelta(days=nights)
            candidates.append(
                AlternativeCandidate(
                    check_in=ci,
                    check_out=co,
                    rooms=(
                        CandidateRoom(
                            room_type_id=pref.room_type_id,
                            adults=original.adults,
                            child_ages=original.child_ages,
                            meal_plan_id=pref.meal_plan_id,
                            rate_plan_id=pref.rate_plan_id,
                        ),
                    ),
                    preference=pref,
                )
            )
        return candidates

    # Same-date and +/- 3-day window shifts; 1..5 rooms
    shifts = [0, 1, -1, 2, -2, 3, -3]
    rt_ids = [rt.room_type_id for rt in room_types]
    for shift in shifts:
        ci = original.check_in + timedelta(days=shift)
        if ci < earliest_arrival:
            continue
        co = ci + timedelta(days=nights)
        max_rooms = min(MAX_ROOMS_PER_CANDIDATE, max(1, original.adults))
        for n_rooms in range(1, max_rooms + 1):
            splits = _split_guests_across_rooms(original.adults, original.child_ages, n_rooms)
            for split in splits:
                # Homogeneous room types first
                for rt_id in rt_ids:
                    candidates.append(
                        AlternativeCandidate(
                            check_in=ci,
                            check_out=co,
                            rooms=tuple(
                                CandidateRoom(
                                    room_type_id=rt_id,
                                    adults=a,
                                    child_ages=c,
                                )
                                for a, c in split
                            ),
                        )
                    )
                # Mixed room types for 2 rooms
                if n_rooms == 2 and len(rt_ids) >= 2:
                    for i in range(len(rt_ids)):
                        for j in range(i + 1, len(rt_ids)):
                            a0, c0 = split[0]
                            a1, c1 = split[1]
                            candidates.append(
                                AlternativeCandidate(
                                    check_in=ci,
                                    check_out=co,
                                    rooms=(
                                        CandidateRoom(room_type_id=rt_ids[i], adults=a0, child_ages=c0),
                                        CandidateRoom(room_type_id=rt_ids[j], adults=a1, child_ages=c1),
                                    ),
                                )
                            )
    return candidates
