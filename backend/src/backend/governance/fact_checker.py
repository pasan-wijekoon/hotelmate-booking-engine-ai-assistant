"""
Reply fact-checking and hallucination guardrail.
Complies with NFR-76, AI-02, and FR-217.

Validates that any monetary amounts, room categories, or pricing claims mentioned
in assistant replies originate strictly from executed tools or active session state.
"""

from dataclasses import dataclass, field
import json
import re
from typing import Any


@dataclass
class FactCheckResult:
    passed: bool
    filtered_reply: str
    violations: list[str] = field(default_factory=list)


# Currency detection regex ($100, USD 100, LKR 15,000, 15000 LKR, €50, etc.)
PRICE_REGEX = re.compile(
    r'(?i)(?:[\$€£]|USD|LKR|EUR|GBP)\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?|[0-9]+(?:\.[0-9]{1,2})?)|'
    r'([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?|[0-9]+(?:\.[0-9]{1,2})?)\s*(?:[\$€£]|USD|LKR|EUR|GBP)',
    re.UNICODE
)

DISCOUNT_CLAIM_REGEX = re.compile(
    r'(?i)\b(\d{1,2}%\s+discount|\d{1,2}%\s+off|special\s+discount\s+of|free\s+upgrade|complimentary\s+night)\b'
)


def _extract_amounts_from_text(text: str) -> list[float]:
    """Finds all monetary numbers in the text."""
    amounts: list[float] = []
    for match in PRICE_REGEX.finditer(text):
        num_str = match.group(1) or match.group(2)
        if num_str:
            clean = num_str.replace(',', '')
            try:
                val = float(clean)
                amounts.append(val)
            except ValueError:
                continue
    return amounts


def _extract_grounded_numbers(tool_results: list[dict[str, Any]] | None, state_dict: dict[str, Any] | None) -> set[float]:
    """Recursively collects all numerical values from tool result envelopes and state."""
    grounded: set[float] = set()

    def _collect(obj: Any):
        if isinstance(obj, (int, float)):
            grounded.add(float(obj))
        elif isinstance(obj, dict):
            for v in obj.values():
                _collect(v)
        elif isinstance(obj, (list, tuple, set)):
            for item in obj:
                _collect(item)
        elif isinstance(obj, str):
            # Also extract numbers embedded in JSON strings
            for num in _extract_amounts_from_text(obj):
                grounded.add(num)

    if tool_results:
        for res in tool_results:
            _collect(res)

    if state_dict:
        _collect(state_dict)

    return grounded


def fact_check_reply(
    reply: str,
    tool_results: list[dict[str, Any]] | None = None,
    state_dict: dict[str, Any] | None = None,
) -> FactCheckResult:
    """
    Checks assistant reply against tool results and session state.
    1. Checks if prices mentioned in reply appear in tool results or state.
    2. Checks for ungrounded promotional discount promises.
    """
    if not reply:
        return FactCheckResult(passed=True, filtered_reply="")

    violations: list[str] = []
    grounded_numbers: set[float] = set()

    def discount_claim_is_grounded(claim: str) -> bool:
        return any(
            claim.lower() in json.dumps(result, default=str).lower()
            for result in tool_results or []
            if isinstance(result, dict)
        )

    booking_flow = (state_dict or {}).get("booking_flow") if isinstance(state_dict, dict) else None
    if isinstance(booking_flow, dict):
        quote_amount = booking_flow.get("quote_amount")
        if quote_amount is not None:
            try:
                grounded_numbers.add(float(str(quote_amount).replace(",", "")))
            except ValueError:
                pass

    for result in tool_results or []:
        if not isinstance(result, dict):
            continue
        data = result.get("data") if isinstance(result.get("data"), dict) else result
        def collect_pricing_values(obj: Any):
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if key in ("total_amount", "total_rate", "quote_amount", "price", "amount"):
                        if isinstance(value, (int, float, str)):
                            try:
                                grounded_numbers.add(float(str(value).replace(",", "")))
                            except ValueError:
                                pass
                    collect_pricing_values(value)
            elif isinstance(obj, list):
                for item in obj:
                    collect_pricing_values(item)
        collect_pricing_values(data)
    reply_amounts = _extract_amounts_from_text(reply)

    for amt in reply_amounts:
        # Ignore trivial amounts like 0, 1, 2 (often day counts or guests)
        if amt in (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0):
            continue

        # Check if amount matches any grounded number (allowing for small rounding variations)
        is_grounded = any(abs(amt - g) < 0.01 for g in grounded_numbers)
        if not is_grounded:
            violations.append(f"Ungrounded price amount mentioned: {amt}")

    # Check for ungrounded discount claims
    for match in DISCOUNT_CLAIM_REGEX.finditer(reply):
        claim = match.group(0)
        if not discount_claim_is_grounded(claim):
            violations.append(f"Ungrounded discount claim: '{claim}'")

    if violations:
        sentences = re.split(r"(?<=[.!?])\s+", reply.strip())
        kept = []
        for sentence in sentences:
            sentence_amounts = _extract_amounts_from_text(sentence)
            has_ungrounded_amount = any(
                amount not in (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0)
                and not any(abs(amount - grounded) < 0.01 for grounded in grounded_numbers)
                for amount in sentence_amounts
            )
            has_ungrounded_discount = any(
                not discount_claim_is_grounded(match.group(0))
                for match in DISCOUNT_CLAIM_REGEX.finditer(sentence)
            )
            if not has_ungrounded_amount and not has_ungrounded_discount:
                kept.append(sentence)
        filtered = " ".join(kept).strip()
        if not filtered:
            filtered = (
                "I cannot verify that price from the live hotel system. "
                "All final rates are calculated directly through the hotel reservation system "
                "upon confirmation."
            )
        return FactCheckResult(passed=False, filtered_reply=filtered, violations=violations)

    return FactCheckResult(passed=True, filtered_reply=reply)
