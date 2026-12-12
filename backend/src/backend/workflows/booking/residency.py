"""Pure residency classification and publishability rules (BL-02, D-03)."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from backend.helpers.models import CountryInfo, HotelProfile

RESIDENCY_PROMPT = "Which country do you live in?"
_RESIDENT_TOKENS = frozenset({"sri lanka", "lk", "lka"})


class ResidencyStatus(StrEnum):
    RESIDENT = "resident"
    NON_RESIDENT = "non_resident"


@dataclass(frozen=True, slots=True)
class ResidencyClassification:
    known: bool
    status: ResidencyStatus | None
    normalized_country: str | None
    country_id: int | None = None
    prompt: str | None = None


@dataclass(frozen=True, slots=True)
class HotelContactDetails:
    name: str
    phone: str | None
    email: str | None
    web: str | None
    address: str | None


@dataclass(frozen=True, slots=True)
class ResidencyPublishCheck:
    allowed: bool
    residency: ResidencyStatus
    reason: str | None = None
    contact: HotelContactDetails | None = None


def hotel_contact_details(profile: HotelProfile) -> HotelContactDetails:
    return HotelContactDetails(
        name=profile.name,
        phone=profile.phone,
        email=profile.email,
        web=profile.web,
        address=profile.address,
    )


def classify_residency(
    country: str | None,
    *,
    countries: Sequence[CountryInfo] = (),
) -> ResidencyClassification:
    """Classify guest residency: Sri Lanka = Resident, any other country = Non-resident (BL-02, D-03)."""
    if country is None or not country.strip():
        return ResidencyClassification(
            known=False,
            status=None,
            normalized_country=None,
            prompt=RESIDENCY_PROMPT,
        )

    cleaned = " ".join(country.strip().split())
    lowered = cleaned.lower()

    matched_country: CountryInfo | None = None
    for item in countries:
        if (
            item.country.strip().lower() == lowered
            or item.flag_code.strip().lower() == lowered
        ):
            matched_country = item
            break

    is_sri_lanka = lowered in _RESIDENT_TOKENS or (
        matched_country is not None
        and (
            matched_country.country.strip().lower() == "sri lanka"
            or matched_country.flag_code.strip().lower() in {"lk", "lka"}
        )
    )

    status = ResidencyStatus.RESIDENT if is_sri_lanka else ResidencyStatus.NON_RESIDENT
    canonical_name = matched_country.country if matched_country is not None else cleaned
    return ResidencyClassification(
        known=True,
        status=status,
        normalized_country=canonical_name,
        country_id=matched_country.country_id if matched_country is not None else None,
    )


def check_residency_publishable(
    residency: ResidencyStatus,
    profile: HotelProfile,
) -> ResidencyPublishCheck:
    """Ensure the hotel publishes rates for the guest's residency (BL-02)."""
    if residency is ResidencyStatus.RESIDENT and not profile.publish_resident_rates:
        return ResidencyPublishCheck(
            allowed=False,
            residency=residency,
            reason=(
                "Resident rates cannot be booked online at this hotel. "
                "Please contact the hotel directly."
            ),
            contact=hotel_contact_details(profile),
        )
    if residency is ResidencyStatus.NON_RESIDENT and not profile.publish_non_resident_rates:
        return ResidencyPublishCheck(
            allowed=False,
            residency=residency,
            reason=(
                "Non-resident rates cannot be booked online at this hotel. "
                "Please contact the hotel directly."
            ),
            contact=hotel_contact_details(profile),
        )
    return ResidencyPublishCheck(allowed=True, residency=residency)
