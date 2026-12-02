import re


DEFAULT_AGENT_NAMES = (
    "availability_check",
    "availability_suggestion",
    "rate_plan_selection",
    "meal_plan_selection",
    "upselling",
    "booking",
    "payment",
    "hotel_information",
)
RESERVED_AGENT_NAMES = frozenset(DEFAULT_AGENT_NAMES)


def safe_agent_name(name: str) -> str:
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", name or "").strip("_").lower()
    return safe_name or "specialized_agent"


def is_reserved_agent_name(name: str) -> bool:
    safe_name = safe_agent_name(name)
    return (
        safe_name in RESERVED_AGENT_NAMES
        or safe_name.startswith("delegate_")
        or name.strip().lower().startswith("delegate_")
    )
