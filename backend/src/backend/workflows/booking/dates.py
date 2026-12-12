"""Pure date and minimum-stay validation rules (BL-03, D-110, O-18)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from backend.helpers.models import MinStayRow


class DateFailureCode(StrEnum):
    CHECK_IN_IN_PAST = "CHECK_IN_IN_PAST"
    CHECK_OUT_NOT_AFTER_CHECK_IN = "CHECK_OUT_NOT_AFTER_CHECK_IN"
    BEFORE_CUTOFF = "BEFORE_CUTOFF"
    MIN_STAY_NOT_MET = "MIN_STAY_NOT_MET"


@dataclass(frozen=True, slots=True)
class DateValidationResult:
    valid: bool
    check_in: date
    check_out: date
    nights: int
    earliest_arrival: date
    required_min_stay: int
    failure_codes: tuple[DateFailureCode, ...] = ()
    reason: str | None = None
    suggested_check_in: date | None = None
    suggested_check_out: date | None = None


def iter_stay_nights(check_in: date, check_out: date) -> tuple[date, ...]:
    """Return each night date from check-in up to the day before check-out."""
    nights = (check_out - check_in).days
    if nights <= 0:
        return ()
    return tuple(check_in + timedelta(days=offset) for offset in range(nights))


def required_min_stay_for_dates(
    check_in: date,
    check_out: date,
    min_stay_rows: Sequence[MinStayRow],
    *,
    room_type_id: int | None = None,
    plan_min_stay: int = 1,
) -> int:
    """Highest minimum stay across the requested nights and optional rate plan (BL-03, BL-05)."""
    nights = set(iter_stay_nights(check_in, check_out))
    required = max(1, plan_min_stay)
    if not nights:
        return required
    for row in min_stay_rows:
        if room_type_id is not None and row.room_type_id != room_type_id:
            continue
        if row.date in nights and row.min_stay > required:
            required = row.min_stay
    return required


def validate_dates(
    check_in: date,
    check_out: date,
    *,
    hotel_date: date,
    cutoff_days: int = 0,
    min_stay_rows: Sequence[MinStayRow] = (),
    room_type_id: int | None = None,
    plan_min_stay: int = 1,
) -> DateValidationResult:
    """Validate stay dates against hotel_date, cutoffDays (D-110), and min stay (BL-03).

    Closed-to-arrival is intentionally not checked (known limitation O-18 / D-128).
    """
    safe_cutoff = max(0, cutoff_days)
    earliest_arrival = hotel_date + timedelta(days=safe_cutoff)
    raw_nights = (check_out - check_in).days
    nights = max(0, raw_nights)
    failures: list[DateFailureCode] = []

    if check_in < hotel_date:
        failures.append(DateFailureCode.CHECK_IN_IN_PAST)
    elif check_in < earliest_arrival:
        failures.append(DateFailureCode.BEFORE_CUTOFF)

    if raw_nights <= 0:
        failures.append(DateFailureCode.CHECK_OUT_NOT_AFTER_CHECK_IN)

    required_min = required_min_stay_for_dates(
        check_in,
        check_out,
        min_stay_rows,
        room_type_id=room_type_id,
        plan_min_stay=plan_min_stay,
    )
    if raw_nights > 0 and raw_nights < required_min:
        failures.append(DateFailureCode.MIN_STAY_NOT_MET)

    if not failures:
        return DateValidationResult(
            valid=True,
            check_in=check_in,
            check_out=check_out,
            nights=raw_nights,
            earliest_arrival=earliest_arrival,
            required_min_stay=required_min,
        )

    suggested_in = check_in if check_in >= earliest_arrival else earliest_arrival
    suggested_nights = max(1, raw_nights, required_min)
    suggested_out = suggested_in + timedelta(days=suggested_nights)

    reasons: list[str] = []
    if DateFailureCode.CHECK_IN_IN_PAST in failures:
        reasons.append(
            f"Check-in {check_in.isoformat()} is in the past; "
            f"earliest arrival is {earliest_arrival.isoformat()}."
        )
    if DateFailureCode.BEFORE_CUTOFF in failures:
        reasons.append(
            f"Arrival must be at least {safe_cutoff} day(s) after {hotel_date.isoformat()}; "
            f"earliest bookable arrival is {earliest_arrival.isoformat()}."
        )
    if DateFailureCode.CHECK_OUT_NOT_AFTER_CHECK_IN in failures:
        reasons.append("Check-out must be at least one day after check-in.")
    if DateFailureCode.MIN_STAY_NOT_MET in failures:
        reasons.append(
            f"Minimum stay for these dates is {required_min} night(s), "
            f"but {raw_nights} night(s) were requested."
        )

    return DateValidationResult(
        valid=False,
        check_in=check_in,
        check_out=check_out,
        nights=nights,
        earliest_arrival=earliest_arrival,
        required_min_stay=required_min,
        failure_codes=tuple(failures),
        reason=" ".join(reasons),
        suggested_check_in=suggested_in,
        suggested_check_out=suggested_out,
    )
