"""Server-side booking price normalization and comparison helpers."""

from decimal import Decimal, InvalidOperation
from typing import Any


MONEY_QUANTUM = Decimal("0.01")


def normalize_money(value: Any) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("PMS returned an invalid monetary amount.") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError("PMS returned an invalid monetary amount.")
    return amount.quantize(MONEY_QUANTUM)


def calculate_server_total(raw: dict[str, Any], children: int = 0) -> Decimal:
    """Normalize a PMS total.

    Temporary rule: until PMS ownership confirms child pricing, an explicit
    childRate is added once for each declared child.
    """
    total = normalize_money(
        raw.get("totalRate")
        or raw.get("total_rate")
        or raw.get("amount")
        or raw.get("total")
        or "0"
    )
    child_rate = raw.get("childRate", raw.get("child_rate"))
    if child_rate is not None and children > 0:
        total += normalize_money(child_rate) * children
    return total.quantize(MONEY_QUANTUM)


def money_matches(left: Any, right: Any) -> bool:
    try:
        return normalize_money(left) == normalize_money(right)
    except ValueError:
        return False
