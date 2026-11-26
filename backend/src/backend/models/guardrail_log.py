"""
Guardrail decision and audit log data models.
Complies with FR-168, NFR-29, and NFR-42.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class GuardrailAction(str, Enum):
    ALLOWED = "allowed"
    CHANGED = "changed"
    BLOCKED = "blocked"


class GuardrailType(str, Enum):
    INPUT_INJECTION = "input_injection"
    TOOL_INJECTION = "tool_injection"
    CARD_REJECTION = "card_rejection"
    FACT_CHECK = "fact_check"
    PII_MASKING = "pii_masking"


class GuardrailDecision(BaseModel):
    hotel_id: int
    session_id: str
    guardrail_type: GuardrailType
    action: GuardrailAction
    reason: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
