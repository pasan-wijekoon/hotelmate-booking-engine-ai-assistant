"""
Guardrail decision audit logging service.
Complies with FR-168 and NFR-42 (tamper-evident audit logging with masked PII).
"""

import logging
from typing import Any
from backend.database.database import db_manager
from backend.models.documents import GuardrailLogDocument
from backend.models.guardrail_log import GuardrailDecision, GuardrailAction, GuardrailType
from backend.governance.masking import mask_all_sensitive

logger = logging.getLogger(__name__)


class AuditLogger:
    """Logs guardrail decisions asynchronously to database and structured log."""

    async def log_decision(
        self,
        hotel_id: int,
        session_id: str,
        guardrail_type: GuardrailType | str,
        action: GuardrailAction | str,
        reason: str,
        details: dict[str, Any] | None = None,
    ) -> GuardrailDecision:
        """Records a guardrail decision with masked sensitive details."""
        clean_details = {}
        if details:
            for k, v in details.items():
                if isinstance(v, str):
                    clean_details[k] = mask_all_sensitive(v)
                else:
                    clean_details[k] = v

        if isinstance(guardrail_type, str):
            guardrail_type = GuardrailType(guardrail_type)
        if isinstance(action, str):
            action = GuardrailAction(action)

        decision = GuardrailDecision(
            hotel_id=hotel_id,
            session_id=session_id,
            guardrail_type=guardrail_type,
            action=action,
            reason=reason,
            details=clean_details,
        )

        logger.info(
            "GUARDRAIL_DECISION [%s] type=%s action=%s session=%s reason=%s",
            hotel_id,
            guardrail_type.value,
            action.value,
            session_id,
            reason,
        )

        db = db_manager.db
        if db is not None:
            try:
                await GuardrailLogDocument(**decision.model_dump()).insert()
            except Exception as exc:
                logger.error("Failed to write guardrail log to DB: %s", exc)

        return decision


default_audit_logger = AuditLogger()
