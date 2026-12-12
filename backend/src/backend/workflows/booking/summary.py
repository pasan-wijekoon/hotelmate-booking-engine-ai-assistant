"""Pure booking summary, typed-'yes' confirmation matcher, and pre-commit re-check (BL-11, D-42, D-64, D-65)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
import re
import unicodedata

from backend.gateway.facts import ApprovalSource, Summary, Upsell
from backend.helpers.models import RateCalculation, RoomAvailabilityRow
from backend.workflows.booking.capacity import MarkedAdultNotice, min_free_rooms
from backend.workflows.booking.state import BookingState

# Whole-message confirmation phrases across all six supported languages (D-64).
TYPED_YES_PHRASES: dict[str, frozenset[str]] = {
    "en": frozenset({"yes", "confirm", "confirmed", "yes please", "i confirm", "book it", "proceed"}),
    "si": frozenset({"ඔව්", "තහවුරු කරන්න", "හරි", "එකඟයි"}),
    "ta": frozenset({"ஆம்", "உறுதிப்படுத்து", "சரி", "உறுதி செய்க"}),
    "de": frozenset({"ja", "bestätigen", "ich bestätige", "ja bitte"}),
    "fr": frozenset({"oui", "confirmer", "je confirme", "oui merci"}),
    "lt": frozenset({"taip", "patvirtinu", "patvirtinti", "gerai"}),
}

_ALL_CONFIRM_PHRASES: dict[str, str] = {
    phrase: lang
    for lang, phrases in TYPED_YES_PHRASES.items()
    for phrase in phrases
}
_TRAILING_PUNCT_RE = re.compile(r"[\s.!?,;:]+$")
_LEADING_SPACE_RE = re.compile(r"^\s+")


@dataclass(frozen=True, slots=True)
class TypedYesMatch:
    matched: bool
    language: str | None
    normalized_text: str


@dataclass(frozen=True, slots=True)
class SummaryConfirmEvent:
    summary_id: str
    version: int
    source: ApprovalSource
    method: str  # "button" or "typed"
    message_text: str | None = None


@dataclass(frozen=True, slots=True)
class SummaryRoomLine:
    room_type_id: int
    room_type_name: str
    rate_plan_id: int
    meal_plan_id: int
    adults: int
    children: int
    infants: int
    amount: Decimal


@dataclass(frozen=True, slots=True)
class BookingSummary:
    summary_id: str
    version: int
    check_in: date
    check_out: date
    rooms: tuple[SummaryRoomLine, ...]
    upsells: tuple[Upsell, ...]
    marked_adults: tuple[MarkedAdultNotice, ...]
    rooms_total: Decimal
    upsells_total: Decimal
    total: Decimal
    currency: str
    hotel_policy_text: str | None = None
    final_only_when_paid_notice: str = (
        "Your booking is final only when payment succeeds."
    )
    rechecked_version: int | None = None

    def to_gate_summary(self) -> Summary:
        return Summary(
            summary_id=self.summary_id,
            version=self.version,
            total=self.total,
            currency=self.currency,
            booking={
                "check_in": self.check_in.isoformat(),
                "check_out": self.check_out.isoformat(),
                "rooms": [
                    {
                        "room_type_id": r.room_type_id,
                        "rate_plan_id": r.rate_plan_id,
                        "meal_plan_id": r.meal_plan_id,
                        "adults": r.adults,
                        "children": r.children,
                        "infants": r.infants,
                        "amount": str(r.amount),
                    }
                    for r in self.rooms
                ],
            },
            upsells=self.upsells,
            rechecked_version=self.rechecked_version,
        )


@dataclass(frozen=True, slots=True)
class RecheckChange:
    code: str
    detail: str


@dataclass(frozen=True, slots=True)
class RecheckResult:
    passed: bool
    summary: BookingSummary
    changes: tuple[RecheckChange, ...] = ()
    next_checkpoint: str | None = None  # "HL-02" when changed


def _normalize_confirm_text(text: str) -> str:
    nfkc = unicodedata.normalize("NFKC", text)
    stripped = _TRAILING_PUNCT_RE.sub("", _LEADING_SPACE_RE.sub("", nfkc))
    return " ".join(stripped.lower().split())


def match_typed_yes(message: str, language: str | None = None) -> TypedYesMatch:
    """Strict whole-message typed-'yes' matcher across 6 languages (D-64)."""
    normalized = _normalize_confirm_text(message)
    if not normalized:
        return TypedYesMatch(matched=False, language=None, normalized_text="")

    if language is not None and language in TYPED_YES_PHRASES:
        if normalized in TYPED_YES_PHRASES[language]:
            return TypedYesMatch(matched=True, language=language, normalized_text=normalized)

    matched_lang = _ALL_CONFIRM_PHRASES.get(normalized)
    if matched_lang is not None:
        return TypedYesMatch(matched=True, language=matched_lang, normalized_text=normalized)

    return TypedYesMatch(matched=False, language=None, normalized_text=normalized)


def can_accept_typed_yes(
    *,
    current_state: BookingState,
    next_message_after_summary: bool,
    message: str,
    language: str | None = None,
) -> TypedYesMatch:
    """Typed 'yes' counts ONLY when awaiting confirm on the next message after summary (BL-11 step 3, D-64)."""
    if current_state is not BookingState.AWAITING_CONFIRM or not next_message_after_summary:
        return TypedYesMatch(
            matched=False,
            language=None,
            normalized_text=_normalize_confirm_text(message),
        )
    return match_typed_yes(message, language=language)


def build_summary_confirm_event(
    summary: BookingSummary,
    *,
    method: str,
    message_text: str | None = None,
) -> SummaryConfirmEvent:
    """Create HL-01 recorded confirmation event bound to summary_id and version."""
    source = (
        ApprovalSource.WIDGET_BUTTON
        if method == "button"
        else ApprovalSource.TYPED_YES
    )
    return SummaryConfirmEvent(
        summary_id=summary.summary_id,
        version=summary.version,
        source=source,
        method=method,
        message_text=message_text if method == "typed" else None,
    )


def build_booking_summary(
    *,
    summary_id: str,
    version: int,
    check_in: date,
    check_out: date,
    rooms: Sequence[SummaryRoomLine],
    upsells: Sequence[Upsell] = (),
    marked_adults: Sequence[MarkedAdultNotice] = (),
    currency: str,
    hotel_policy_text: str | None = None,
) -> BookingSummary:
    rooms_total = sum((r.amount for r in rooms), Decimal("0"))
    upsells_total = sum((u.amount for u in upsells), Decimal("0"))
    return BookingSummary(
        summary_id=summary_id,
        version=version,
        check_in=check_in,
        check_out=check_out,
        rooms=tuple(rooms),
        upsells=tuple(upsells),
        marked_adults=tuple(marked_adults),
        rooms_total=rooms_total,
        upsells_total=upsells_total,
        total=rooms_total + upsells_total,
        currency=currency,
        hotel_policy_text=hotel_policy_text,
    )


def recheck_summary(
    summary: BookingSummary,
    *,
    live_availability: Sequence[RoomAvailabilityRow],
    live_rate_calcs: Mapping[int, RateCalculation],
    live_upsell_amounts: Mapping[str, Decimal] | None = None,
) -> RecheckResult:
    """Pre-commit re-check of free rooms, live room rates, and upsells (BL-11 step 4, D-42, D-65)."""
    changes: list[RecheckChange] = []

    # 1. Check aggregate room availability per room_type_id
    needed_by_rt: dict[int, int] = {}
    for room in summary.rooms:
        needed_by_rt[room.room_type_id] = needed_by_rt.get(room.room_type_id, 0) + 1

    for rt_id, needed in needed_by_rt.items():
        free = min_free_rooms(rt_id, summary.check_in, summary.check_out, live_availability)
        if free < needed:
            changes.append(
                RecheckChange(
                    code="AVAILABILITY_CHANGED",
                    detail=f"Room type {rt_id} has {free} free room(s), {needed} needed.",
                )
            )

    # 2. Check live calculate-rate amounts per room
    updated_rooms: list[SummaryRoomLine] = []
    for idx, room in enumerate(summary.rooms):
        calc = live_rate_calcs.get(idx)
        if calc is None or not calc.quotable:
            changes.append(
                RecheckChange(
                    code="RATE_UNAVAILABLE",
                    detail=f"Room {idx + 1} ({room.room_type_name}) rate is no longer quotable.",
                )
            )
            updated_rooms.append(room)
            continue
        if calc.total != room.amount:
            changes.append(
                RecheckChange(
                    code="PRICE_CHANGED",
                    detail=(
                        f"Room {idx + 1} ({room.room_type_name}) price changed from "
                        f"{room.amount} to {calc.total} {summary.currency}."
                    ),
                )
            )
            updated_rooms.append(replace(room, amount=calc.total))
        else:
            updated_rooms.append(room)

    # 3. Check live upsell amounts
    updated_upsells: list[Upsell] = []
    upsell_map = live_upsell_amounts or {}
    for upsell in summary.upsells:
        if upsell.package_id in upsell_map and upsell_map[upsell.package_id] != upsell.amount:
            new_amt = upsell_map[upsell.package_id]
            changes.append(
                RecheckChange(
                    code="UPSELL_PRICE_CHANGED",
                    detail=(
                        f"Add-on {upsell.package_id} price changed from "
                        f"{upsell.amount} to {new_amt} {summary.currency}."
                    ),
                )
            )
            updated_upsells.append(replace(upsell, amount=new_amt))
        else:
            updated_upsells.append(upsell)

    if changes:
        rooms_total = sum((r.amount for r in updated_rooms), Decimal("0"))
        upsells_total = sum((u.amount for u in updated_upsells), Decimal("0"))
        revised = replace(
            summary,
            version=summary.version + 1,
            rooms=tuple(updated_rooms),
            upsells=tuple(updated_upsells),
            rooms_total=rooms_total,
            upsells_total=upsells_total,
            total=rooms_total + upsells_total,
            rechecked_version=None,
        )
        return RecheckResult(
            passed=False,
            summary=revised,
            changes=tuple(changes),
            next_checkpoint="HL-02",
        )

    confirmed = replace(summary, rechecked_version=summary.version)
    return RecheckResult(passed=True, summary=confirmed)
