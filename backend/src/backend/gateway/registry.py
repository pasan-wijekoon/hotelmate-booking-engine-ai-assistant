"""Helpers, their classes, and which caller may use which (DFD 5, 6.2, P-41)."""

from dataclasses import dataclass
from enum import IntEnum, StrEnum


class Helper(IntEnum):
    """Default nano helpers by DFD number. Helper 13 is retired (D-82)."""

    HOTEL_PROFILE = 1
    IBE_CONFIG = 2
    ROOM_TYPES = 3
    ROOM_AVAILABILITY = 4
    MIN_STAY = 5
    RATE_PLANS = 6
    MEAL_PLANS_AND_COUNTRIES = 7
    CALCULATE_RATE = 8
    PACKAGES = 9
    EXCHANGE_RATE = 10
    CREATE_RESERVATION = 11
    CREATE_PAYMENT_SESSION = 12
    SEARCH_DOCUMENTS = 14
    SEND_EMAIL = 15
    PAYMENT_RETURN = 16
    CHECK_STAY_CANDIDATE = 17
    SET_RESERVATION_PAID = 18
    POST_CHARGE = 19


WRITE_HELPERS = frozenset(
    {
        Helper.CREATE_RESERVATION,
        Helper.CREATE_PAYMENT_SESSION,
        Helper.SEND_EMAIL,
        Helper.SET_RESERVATION_PAID,
        Helper.POST_CHARGE,
    }
)


class Mode(StrEnum):
    RULES = "R"
    LANGUAGE = "M"
    GOVERNED = "G"
    HUMAN = "H"


@dataclass(frozen=True, slots=True)
class Caller:
    caller_id: str
    mode: Mode
    helpers: frozenset[Helper]


def _caller(caller_id: str, mode: Mode, *numbers: int) -> Caller:
    return Caller(caller_id, mode, frozenset(Helper(n) for n in numbers))


CUSTOM_ASSISTANT_PREFIX = "custom:"
CUSTOM_HELPER_PREFIX = "custom_helper:"


# Allocation of DFD 3.9. A change of mode is a release change (HL-12).
DEFAULT_CALLERS = (
    # Micro assistants. Stay Search is a mix: this entry is its alternatives
    # search (G); its rule and language parts are registered separately.
    _caller("stay_search", Mode.GOVERNED, 1, 2, 3, 4, 5, 7, 17),
    _caller("rates_meal_plans", Mode.RULES, 1, 5, 6, 7, 8, 14),
    _caller("offers_upsell", Mode.GOVERNED, 9, 10),
    _caller("booking", Mode.RULES, 4, 8, 10, 11, 15, 18, 19),
    _caller("payment", Mode.RULES, 12, 16),
    _caller("hotel_information", Mode.GOVERNED, 1, 14),
    # Code with no AI: callback processing, transcripts, recovery, alerts.
    _caller("backend", Mode.RULES, *Helper),
    # Rule parts of the pipeline (R). They never call the AI service.
    _caller("stay_search.standard_check", Mode.RULES, 1, 2, 3, 4, 5, 7),
    _caller("platform_entry", Mode.RULES, 1, 15),
    _caller("session_manager", Mode.RULES),
    _caller("input_check.mask", Mode.RULES),
    _caller("router", Mode.RULES),
    _caller("verifier", Mode.RULES),  # ready-made plans
    _caller("supervisor", Mode.RULES),
    _caller("price_check", Mode.RULES, 8),
    _caller("reply_check.rules", Mode.RULES),
    # Language layer (M): reads or writes text, chooses no action.
    _caller("language_detection", Mode.LANGUAGE),
    _caller("input_check.classifier", Mode.LANGUAGE),
    _caller("reply_check.classifier", Mode.LANGUAGE),
    _caller("stay_search.extract", Mode.LANGUAGE),
    _caller("rates_meal_plans.explain", Mode.LANGUAGE),
    _caller("booking.phrase", Mode.LANGUAGE),
    _caller("hotel_information.answer", Mode.LANGUAGE),
    # Governed agents (G) besides the assistants above.
    _caller("planner", Mode.GOVERNED),
    _caller("verifier.new_plan", Mode.GOVERNED),
    # Human checkpoints (H): a person decides, as a recorded event.
    _caller("human_checkpoint", Mode.HUMAN),
)


def custom_assistant(caller_id: str) -> Caller:
    """Custom micro assistants get every default helper (E4-T17), mode G."""
    return Caller(
        f"{CUSTOM_ASSISTANT_PREFIX}{caller_id}", Mode.GOVERNED, frozenset(Helper)
    )


def custom_helper(helper_id: str) -> Caller:
    """A custom nano helper is a rule-mode tool with no model of its own."""
    return Caller(f"{CUSTOM_HELPER_PREFIX}{helper_id}", Mode.RULES, frozenset())
