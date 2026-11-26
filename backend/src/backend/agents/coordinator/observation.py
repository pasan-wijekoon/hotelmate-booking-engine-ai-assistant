"""Structured, secret-safe results returned to the coordinator after tool calls."""

from dataclasses import dataclass
import json
import re
from typing import Any, Literal

from backend.governance.masking import mask_all_sensitive
from backend.service.pms_client import PmsHttpError, PmsTimeout, PmsUnavailable

ErrorKind = Literal[
    "auth",
    "validation",
    "transient",
    "not_found",
    "business_rule",
    "unknown",
]

_PRIVATE_KEY = re.compile(
    r"(?:guest.?name|guest.?email|guest.?phone|email|phone|card|cvv|token|password|secret|authorization|stack|traceback)",
    re.IGNORECASE,
)


def safe_text(value: str) -> str:
    scrubbed = re.sub(
        r"(?i)\b(?:bearer\s+)?(?:access[_ -]?token|api[_ -]?key|password)\s*[:=]\s*\S+",
        "[REDACTED]",
        value,
    )
    scrubbed = mask_all_sensitive(scrubbed)
    scrubbed = re.sub(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        "[REDACTED]",
        scrubbed,
    )
    def redact_phone(match: re.Match[str]) -> str:
        candidate = match.group(0)
        if re.fullmatch(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", candidate):
            return candidate
        if re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", candidate):
            return candidate
        return "[REDACTED]"

    scrubbed = re.sub(
        r"(?<!\d)(?:\+?\d[\s().-]*){7,15}(?!\d)",
        redact_phone,
        scrubbed,
    )
    scrubbed = re.sub(
        r"(?i)\b(?:my name is|guest name[:=])\s+[A-Z][A-Za-z'-]*(?:\s+[A-Z][A-Za-z'-]*)?",
        "[REDACTED]",
        scrubbed,
    )
    return scrubbed


def _safe_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _safe_value(item)
            for key, item in value.items()
            if not _PRIVATE_KEY.search(str(key))
        }
    if isinstance(value, list):
        return [_safe_value(item) for item in value]
    if isinstance(value, tuple):
        return [_safe_value(item) for item in value]
    if isinstance(value, str):
        return safe_text(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


def classify(error: Any) -> tuple[ErrorKind, bool, str]:
    """Classify an exception or legacy tool error envelope for safe model guidance."""
    message = str(error)
    code = ""
    if isinstance(error, PmsHttpError):
        status = error.status_code
        if status in (401, 403):
            return (
                "auth",
                False,
                "System credentials problem. Do not retry. Tell the guest you cannot check live data and offer the front desk.",
            )
        if status == 404:
            return "not_found", False, "Resource does not exist; do not retry."
        if status == 429 or status >= 500:
            return (
                "transient",
                True,
                "May succeed once more; if it fails again, apologise and offer the front desk.",
            )
        return "unknown", False, "Do not repeat the same request without a new input."
    if isinstance(error, PmsUnavailable):
        if "token" in message.lower() or "credential" in message.lower():
            return (
                "auth",
                False,
                "System credentials problem. Do not retry. Tell the guest you cannot check live data and offer the front desk.",
            )
        return (
            "transient",
            True,
            "May succeed once more; if it fails again, apologise and offer the front desk.",
        )
    if isinstance(error, PmsTimeout):
        return (
            "transient",
            True,
            "May succeed once more; if it fails again, apologise and offer the front desk.",
        )
    if isinstance(error, ValueError):
        return "validation", False, f"Ask the guest to correct the input: {message}."

    if isinstance(error, dict):
        error_body = error.get("error")
        if isinstance(error_body, dict):
            code = str(error_body.get("code") or "")
            message = str(error_body.get("message") or "")
            kind = error_body.get("kind")
            retryable = error_body.get("retryable")
        else:
            code = str(error.get("code") or error.get("reason") or "")
            message = str(error_body or error.get("message") or "")
            kind = error.get("kind")
            retryable = error.get("retryable")
        if kind in ("auth", "validation", "transient", "not_found", "business_rule", "unknown"):
            default_retryable = kind == "transient"
            should_retry = retryable if isinstance(retryable, bool) else default_retryable
            hints = {
                "auth": "System credentials problem. Do not retry. Tell the guest you cannot check live data and offer the front desk.",
                "validation": f"Ask the guest to correct the input: {safe_text(message)}.",
                "transient": "May succeed once more; if it fails again, apologise and offer the front desk.",
                "not_found": "Resource does not exist; do not retry.",
                "business_rule": safe_text(message) or "Complete the required booking step first.",
                "unknown": "Do not repeat the same request without a new input.",
            }
            return kind, should_retry, hints[kind]
        nested_meta = error.get("meta")
        if isinstance(nested_meta, dict):
            nested_error = nested_meta.get("error")
            if isinstance(nested_error, str):
                message = f"{message} {nested_error}".strip()
            elif isinstance(nested_error, dict):
                message = f"{message} {nested_error.get('message', '')}".strip()
                code = code or str(nested_error.get("code") or "")

    lowered = f"{code} {message}".lower()
    status_match = re.search(r"\b(?:http(?: status| error)?\s*)?(401|403|404|429|5\d\d)\b", lowered)
    if status_match:
        status = int(status_match.group(1))
        if status in (401, 403):
            return (
                "auth",
                False,
                "System credentials problem. Do not retry. Tell the guest you cannot check live data and offer the front desk.",
            )
        if status == 404:
            return "not_found", False, "Resource does not exist; do not retry."
        return (
            "transient",
            True,
            "May succeed once more; if it fails again, apologise and offer the front desk.",
        )
    if "token" in lowered and any(word in lowered for word in ("missing", "not configured", "invalid")):
        return (
            "auth",
            False,
            "System credentials problem. Do not retry. Tell the guest you cannot check live data and offer the front desk.",
        )
    if "validation" in lowered or code == "invalid_query":
        return "validation", False, f"Ask the guest to correct the input: {message}."
    if isinstance(error, dict) and code in ("validation_error", "bad_input"):
        return "validation", False, f"Ask the guest to correct the input: {message}."
    if any(term in lowered for term in ("must be confirmed", "must be explicitly", "before payment", "booking must")):
        return "business_rule", False, message
    if "timeout" in lowered or "temporarily unavailable" in lowered or "network error" in lowered:
        return (
            "transient",
            True,
            "May succeed once more; if it fails again, apologise and offer the front desk.",
        )
    return "unknown", False, "Do not repeat the same request without a new input."


@dataclass
class Observation:
    tool: str
    ok: bool
    data: Any = None
    error_code: str | None = None
    message: str | None = None
    kind: ErrorKind | None = None
    retryable: bool = False
    hint: str | None = None

    @classmethod
    def from_result(cls, tool: str, result: Any) -> "Observation":
        if isinstance(result, dict) and result.get("success") is True:
            data = _safe_value(result.get("data"))
            state_writes = result.get("state_writes")
            if isinstance(data, dict) and isinstance(state_writes, dict):
                data["state_writes"] = _safe_value(state_writes)
            elif isinstance(state_writes, dict):
                data = {"state_writes": _safe_value(state_writes)}
            return cls(tool=tool, ok=True, data=data)
        if isinstance(result, dict):
            error = result.get("error")
            code = None
            message = None
            if isinstance(error, dict):
                code = str(error.get("code") or "") or None
                message = str(error.get("message") or "") or None
            elif error is not None:
                message = str(error)
            classification = classify(result)
            kind, retryable, hint = classification
            safe_message = {
                "auth": "Live hotel information cannot be accessed right now.",
                "transient": "A temporary issue prevented the operation from completing.",
                "not_found": "The requested resource is not available.",
                "business_rule": "The operation cannot be completed until the required booking step is done.",
                "unknown": "The operation could not be completed.",
            }.get(kind, message or "The input needs correction.")
            if kind == "validation":
                safe_message = safe_text(message or "The input needs correction.")[:240]
            return cls(
                tool=tool,
                ok=False,
                error_code=code or (str(result.get("code")) if result.get("code") else None),
                message=safe_message,
                kind=kind,
                retryable=retryable,
                hint=_safe_value(hint),
            )
        kind, retryable, hint = classify(result)
        message = {
            "auth": "Live hotel information cannot be accessed right now.",
            "validation": safe_text(str(result))[:240],
            "transient": "A temporary issue prevented the operation from completing.",
            "not_found": "The requested resource is not available.",
            "business_rule": "The operation cannot be completed until the required booking step is done.",
            "unknown": "The operation could not be completed.",
        }[kind]
        return cls(
            tool=tool,
            ok=False,
            message=message,
            kind=kind,
            retryable=retryable,
            hint=_safe_value(hint),
        )

    def to_model_json(self) -> str:
        payload: dict[str, Any] = {
            "tool": self.tool,
            "ok": self.ok,
        }
        if self.ok:
            payload["data"] = _safe_value(self.data)
        else:
            payload.update({
                "error_code": self.error_code,
                "message": _safe_value(self.message),
                "kind": self.kind or "unknown",
                "retryable": self.retryable,
                "hint": _safe_value(self.hint),
            })
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=True)
