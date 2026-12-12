"""Pure room availability, child age classification, and capacity rules (BL-04, D-33, D-56, D-95, D-114)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from backend.helpers.models import HotelProfile, RoomAvailabilityRow, RoomType
from backend.workflows.booking.dates import iter_stay_nights


class AgeClassification(StrEnum):
    FREE_CHILD = "free_child"
    PAID_CHILD = "paid_child"
    MARKED_ADULT = "marked_adult"


@dataclass(frozen=True, slots=True)
class MarkedAdultNotice:
    age: int
    message: str


@dataclass(frozen=True, slots=True)
class GuestClassificationResult:
    missing_ages: bool
    requested_adults: int
    effective_adults: int
    paid_children: int
    paid_child_ages: tuple[int, ...]
    free_infants: int
    free_infant_ages: tuple[int, ...]
    marked_adults: tuple[MarkedAdultNotice, ...]
    prompt: str | None = None


@dataclass(frozen=True, slots=True)
class CapacityCheckResult:
    fits: bool
    room_type_id: int
    effective_adults: int
    paid_children: int
    failure_codes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StandardAvailabilityResult:
    available_room_type_ids: tuple[int, ...]
    shortfall_reasons: tuple[str, ...]
    guest_classification: GuestClassificationResult


def classify_guests(
    adults: int,
    child_ages: Sequence[int | None],
    *,
    child_age_min: int,
    child_age_max: int,
) -> GuestClassificationResult:
    """Classify guests by hotel childAgeMin/childAgeMax (BL-04, D-95, D-114)."""
    if any(age is None or age < 0 for age in child_ages):
        return GuestClassificationResult(
            missing_ages=True,
            requested_adults=adults,
            effective_adults=adults,
            paid_children=0,
            paid_child_ages=(),
            free_infants=0,
            free_infant_ages=(),
            marked_adults=(),
            prompt="Please share the age of each child before checking room capacity.",
        )

    free_ages: list[int] = []
    paid_ages: list[int] = []
    marked: list[MarkedAdultNotice] = []

    for raw_age in child_ages:
        assert raw_age is not None
        if raw_age < child_age_min:
            free_ages.append(raw_age)
        elif raw_age <= child_age_max:
            paid_ages.append(raw_age)
        else:
            marked.append(
                MarkedAdultNotice(
                    age=raw_age,
                    message=(
                        f"Guest aged {raw_age} is above this hotel's child age limit, "
                        "so this guest is counted as an adult."
                    ),
                )
            )

    return GuestClassificationResult(
        missing_ages=False,
        requested_adults=adults,
        effective_adults=adults + len(marked),
        paid_children=len(paid_ages),
        paid_child_ages=tuple(paid_ages),
        free_infants=len(free_ages),
        free_infant_ages=tuple(free_ages),
        marked_adults=tuple(marked),
    )


def min_free_rooms(
    room_type_id: int,
    check_in: date,
    check_out: date,
    availability_rows: Sequence[RoomAvailabilityRow],
) -> int:
    """Return min over nights of (noOfRooms - sold) for room_type_id (BL-04).

    Returns 0 if any night in the stay is missing from availability_rows.
    """
    nights = iter_stay_nights(check_in, check_out)
    if not nights:
        return 0
    by_date: dict[date, int] = {
        row.date: row.free_rooms
        for row in availability_rows
        if row.room_type_id == room_type_id
    }
    if any(night not in by_date for night in nights):
        return 0
    return min(by_date[night] for night in nights)


def is_room_type_available(
    room_type_id: int,
    check_in: date,
    check_out: date,
    rooms_requested: int,
    availability_rows: Sequence[RoomAvailabilityRow],
) -> bool:
    if rooms_requested <= 0:
        return False
    return min_free_rooms(room_type_id, check_in, check_out, availability_rows) >= rooms_requested


def check_room_capacity(
    room_type: RoomType,
    guests: GuestClassificationResult,
) -> CapacityCheckResult:
    """Check effective adults & paid children against room capacity (BL-04, D-114).

    Free children (< childAgeMin) do not count against adult or child space.
    """
    failures: list[str] = []
    if guests.effective_adults <= 0:
        failures.append("INVALID_ADULT_COUNT")
    if guests.effective_adults > room_type.max_adults:
        failures.append("ADULT_CAPACITY_EXCEEDED")
    if guests.paid_children > room_type.max_children:
        failures.append("CHILD_CAPACITY_EXCEEDED")
    if guests.effective_adults + guests.paid_children > room_type.max_occupancy:
        failures.append("OCCUPANCY_EXCEEDED")

    return CapacityCheckResult(
        fits=not failures,
        room_type_id=room_type.room_type_id,
        effective_adults=guests.effective_adults,
        paid_children=guests.paid_children,
        failure_codes=tuple(failures),
    )


def evaluate_standard_availability(
    *,
    profile: HotelProfile,
    room_types: Sequence[RoomType],
    availability_rows: Sequence[RoomAvailabilityRow],
    check_in: date,
    check_out: date,
    adults: int,
    child_ages: Sequence[int | None] = (),
    rooms_requested: int = 1,
    requested_room_type_id: int | None = None,
) -> StandardAvailabilityResult:
    """Evaluate single-room-type standard check and detect BL-08 shortfall triggers."""
    guests = classify_guests(
        adults,
        child_ages,
        child_age_min=profile.child_age_min,
        child_age_max=profile.child_age_max,
    )
    if guests.missing_ages:
        return StandardAvailabilityResult(
            available_room_type_ids=(),
            shortfall_reasons=(),
            guest_classification=guests,
        )

    free_for_one: list[RoomType] = []
    free_for_requested: list[RoomType] = []
    for rt in room_types:
        min_free = min_free_rooms(rt.room_type_id, check_in, check_out, availability_rows)
        if min_free >= 1:
            free_for_one.append(rt)
        if min_free >= rooms_requested:
            free_for_requested.append(rt)

    shortfalls: list[str] = []
    if not free_for_one:
        shortfalls.append("SOLD_OUT")
        return StandardAvailabilityResult(
            available_room_type_ids=(),
            shortfall_reasons=tuple(shortfalls),
            guest_classification=guests,
        )

    if rooms_requested > 1 and not free_for_requested:
        shortfalls.append("ROOM_COUNT")
        return StandardAvailabilityResult(
            available_room_type_ids=(),
            shortfall_reasons=tuple(shortfalls),
            guest_classification=guests,
        )

    fitting_ids = [
        rt.room_type_id
        for rt in free_for_requested
        if check_room_capacity(rt, guests).fits
    ]
    if not fitting_ids:
        shortfalls.append("OVER_CAPACITY")
        return StandardAvailabilityResult(
            available_room_type_ids=(),
            shortfall_reasons=tuple(shortfalls),
            guest_classification=guests,
        )

    if requested_room_type_id is not None and requested_room_type_id not in fitting_ids:
        shortfalls.append("ROOM_TYPE_UNAVAILABLE")

    return StandardAvailabilityResult(
        available_room_type_ids=tuple(fitting_ids),
        shortfall_reasons=tuple(shortfalls),
        guest_classification=guests,
    )
