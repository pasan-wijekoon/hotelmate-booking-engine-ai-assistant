"""Normalised output and domain models for the 18 default nano helpers."""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Generic, TypeVar

T = TypeVar("T")


class HelperError(RuntimeError):
    """Raised when a helper cannot complete or receives invalid PMS data."""

    def __init__(self, message: str, *, code: str = "HELPER_ERROR", status_code: int | None = None):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class PriceObject:
    """Normalised price record used by price_check and run records (D-32, D-37)."""

    amount: Decimal
    currency: str
    source: str
    fetched_at: datetime
    room_type_id: int | None = None
    rate_plan_id: int | None = None
    meal_plan_id: int | None = None
    nights: int | None = None


@dataclass(frozen=True, slots=True)
class HelperResult(Generic[T]):
    """Normalised output returned by every default nano helper (DFD 6.1)."""

    data: T
    source: str
    fetched_at: datetime
    trace_id: str | None = None
    prices: tuple[PriceObject, ...] = ()


@dataclass(frozen=True, slots=True)
class HotelProfile:
    hotel_id: int
    hotel_guid: str
    hotel_code: str | None
    name: str
    phone: str | None
    email: str | None
    web: str | None
    address: str | None
    currency: str
    child_age_min: int
    child_age_max: int
    publish_resident_rates: bool
    publish_non_resident_rates: bool
    notification_emails: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class IbeConfig:
    hotel_id: int
    cutoff_days: int
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RoomTypeImage:
    image_id: int | None
    room_type_id: int
    url: str
    is_default: bool = False


@dataclass(frozen=True, slots=True)
class RoomType:
    room_type_id: int
    name: str
    description: str | None
    max_adults: int
    max_children: int
    max_occupancy: int
    images: tuple[RoomTypeImage, ...] = ()


@dataclass(frozen=True, slots=True)
class RoomAvailabilityRow:
    room_type_id: int
    date: date
    no_of_rooms: int
    sold: int

    @property
    def free_rooms(self) -> int:
        return max(0, self.no_of_rooms - self.sold)


@dataclass(frozen=True, slots=True)
class MinStayRow:
    room_type_id: int
    date: date
    min_stay: int


@dataclass(frozen=True, slots=True)
class RatePlan:
    rate_plan_id: int
    title: str
    room_type_id: int
    meal_plan_id: int
    rate_code_id: int
    currency_code: str
    child_rate: Decimal
    min_stay: int
    sell_mode: str | None = None
    rate_mode: str | None = None
    primary_occupancy: int | None = None
    increase_by: Decimal | None = None
    decrease_by: Decimal | None = None
    hotel_rates: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True, slots=True)
class MealPlan:
    meal_plan_id: int
    name: str
    short_code: str
    breakfast: bool = False
    lunch: bool = False
    dinner: bool = False


@dataclass(frozen=True, slots=True)
class CountryInfo:
    country_id: int
    country: str
    dial_code: str
    flag_code: str


@dataclass(frozen=True, slots=True)
class DailyRateBreakdown:
    date: date
    adult_rate: Decimal
    child_rate: Decimal
    child_amount: Decimal
    night_total: Decimal


@dataclass(frozen=True, slots=True)
class RateCalculation:
    hotel_id: int
    rate_plan_id: int
    room_type_id: int
    meal_plan_id: int
    currency_code: str
    adults: int
    children: int
    total: Decimal
    average_nightly: Decimal
    daily_rates: tuple[DailyRateBreakdown, ...]
    quotable: bool = True
    unquotable_reason: str | None = None


@dataclass(frozen=True, slots=True)
class PackageInfo:
    package_id: int
    name: str
    price: Decimal
    currency: str
    sales_acc_id: int | None
    description: str | None = None


@dataclass(frozen=True, slots=True)
class CandidateCheckInput:
    candidate_id: str
    room_type_id: int
    check_in: date
    check_out: date
    adults: int
    child_ages: tuple[int, ...] = ()
    meal_plan_id: int | None = None
    rate_plan_id: int | None = None
    is_resident: bool = False
    change_summary: str = ""


@dataclass(frozen=True, slots=True)
class CandidateCheckResult:
    candidate_id: str
    passed: bool
    failure_codes: tuple[str, ...]
    change_summary: str
    rate_plan_id: int | None = None
    meal_plan_id: int | None = None
    price: PriceObject | None = None


@dataclass(frozen=True, slots=True)
class PaymentReturnEvent:
    session_id: str
    order_reference: str
    reservation_id: int
    idempotency_key: str
    raw_event: dict[str, Any]
    verified: bool = False  # Always False until server-side verification (D-141, O-54)
