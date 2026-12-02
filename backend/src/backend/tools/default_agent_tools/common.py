"""
Shared tool utilities, envelope formatting, validators, and description linting.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
import hashlib
import inspect
import json
import re
import re
from typing import Any, Callable, Mapping, get_args, get_origin

from backend.service.pms_client import PmsClient, default_pms_client


@dataclass(frozen=True)
class SessionContext:
    """Session context bound into tools during a chat session."""
    hotel_id: int
    session_id: str
    language: str | None = None
    pms: PmsClient = field(default_factory=lambda: default_pms_client)
    db: Any = None


def classify_residency(country: str) -> str:
    """Map Sri Lanka to the local PMS residency; all other countries are foreign."""
    if not isinstance(country, str) or not country.strip():
        raise ValueError("country must be a non-empty country name.")
    return "local" if country.strip().casefold() == "sri lanka" else "foreign"


def rate_plan_matches_residency(title: Any, residency: str) -> bool:
    """Require an IBE plan title with an explicit resident/non-resident label."""
    if not isinstance(title, str) or residency not in {"local", "foreign"}:
        return False
    normalized = title.casefold()
    if "ibe" not in normalized:
        return False
    non_resident = re.search(r"\bnon[\s_-]*resident\b", normalized) is not None
    resident = re.search(r"\bresident\b", normalized) is not None
    if residency == "local":
        return resident and not non_resident
    return non_resident


def success_envelope(
    data: Any = None,
    meta: dict[str, Any] | None = None,
    state_writes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Uniform success response envelope."""
    res = {
        "success": True,
        "data": data,
        "error": None,
    }
    if meta is not None:
        res["meta"] = meta
    if state_writes is not None:
        res["state_writes"] = state_writes
    return res


def error_envelope(
    code: str,
    message: str,
    meta: dict[str, Any] | None = None,
    kind: str | None = None,
    retryable: bool | None = None,
) -> dict[str, Any]:
    """Uniform error response envelope."""
    error = {
        "code": code,
        "message": message,
    }
    if kind is not None:
        error["kind"] = kind
    if retryable is not None:
        error["retryable"] = retryable
    res = {
        "success": False,
        "data": None,
        "error": error,
    }
    if meta is not None:
        res["meta"] = meta
    return res


def validate_positive_int(value: Any, field_name: str) -> int:
    """Ensure value is a positive integer > 0."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer.")
    return value


def validate_non_negative_int(value: Any, field_name: str) -> int:
    """Ensure value is a non-negative integer >= 0."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer.")
    return value


def booking_summary_hash(summary: dict[str, Any]) -> str:
    """Return the canonical confirmation token for an exact booking summary."""
    payload = {
        key: value for key, value in summary.items()
        if key != "confirmation_token"
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def parse_iso_date(value: Any, field_name: str) -> date:
    """Parse a year-first date, accepting padded or unpadded month/day values."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required.")
    raw = value.strip()
    match = re.fullmatch(r"(\d{4})([-/])(\d{1,2})\2(\d{1,2})", raw)
    if match:
        year, _, month, day = match.groups()
        try:
            return date(int(year), int(month), int(day))
        except ValueError as exc:
            raise ValueError(
                f"{field_name} must be a valid year-first date (YYYY-MM-DD)."
            ) from exc
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        raise ValueError(
            f"{field_name} must use the year-first format YYYY-MM-DD; "
            "ambiguous dates such as 12/4/2026 are not accepted."
        ) from None


def validate_stay_dates(check_in: str, check_out: str) -> tuple[date, date]:
    """Validate check-in and check-out dates."""
    cin = parse_iso_date(check_in, "check_in")
    cout = parse_iso_date(check_out, "check_out")
    if cout <= cin:
        raise ValueError("check_out date must be after check_in date.")
    return cin, cout


def validate_description(description: str, name: str = "tool/agent") -> None:
    """
    Validates that a tool or agent description matches the required structure:
    - Inputs: ...
    - Output: ...
    """
    if not description or not isinstance(description, str):
        raise ValueError(f"{name} description is empty or not a string.")
    if "Inputs:" not in description:
        raise ValueError(f"{name} description is missing 'Inputs:' section.")
    if "Output:" not in description:
        raise ValueError(f"{name} description is missing 'Output:' section.")


def _parameters_schema_from_signature(fn: Callable[..., Any]) -> dict[str, Any]:
    """Derive a conservative JSON Schema from a tool function signature."""
    properties: dict[str, Any] = {}
    required: list[str] = []

    for parameter in inspect.signature(fn).parameters.values():
        if parameter.name in ("hotel_id", "ctx", "payload_spec"):
            continue
        if parameter.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue

        name = parameter.name
        annotation = parameter.annotation
        origin = get_origin(annotation)
        args = get_args(annotation)
        if annotation in (int, "int") or name.endswith("_id") or name in (
            "adults", "children", "nights", "stay_nights", "room_count",
            "guest_count", "quantity",
        ):
            schema: dict[str, Any] = {"type": "integer"}
        elif annotation in (float, "float") or name.endswith("_amount"):
            schema = {"type": "number"}
        elif annotation in (bool, "bool"):
            schema = {"type": "boolean"}
        elif origin is list or annotation in (list, "list") or name.endswith("_ids") or name == "package_choices":
            item_type = args[0] if origin is list and args else str
            item_schema = {"type": "integer"} if item_type in (int, "int") else {"type": "string"}
            schema = {"type": "array", "items": item_schema}
        elif name in ("check_in", "check_out"):
            schema = {"type": "string", "format": "date"}
        else:
            schema = {"type": "string"}

        if parameter.default is not inspect.Parameter.empty:
            if parameter.default is not None:
                schema["default"] = parameter.default
        else:
            required.append(name)
        properties[name] = schema

    result: dict[str, Any] = {
        "type": "object",
        "properties": properties,
    }
    if required:
        result["required"] = required
    return result


@dataclass
class ToolDefinition:
    name: str
    description: str
    fn: Callable[..., Any]
    parameters_schema: dict[str, Any] | None = None

    def __post_init__(self):
        validate_description(self.description, self.name)
        if self.parameters_schema is None:
            self.parameters_schema = _parameters_schema_from_signature(self.fn)
