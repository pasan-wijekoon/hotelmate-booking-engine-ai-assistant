"""Beanie persistence documents for MongoDB collections."""

from typing import Any

from beanie import Document
from pydantic import Field

from backend.models.agent import Agent
from backend.models.agent_state import AgentState
from backend.models.audit_log import AuditLog
from backend.models.chat_session import ChatSession
from backend.models.chatwidget_config import ChatWidgetConfig
from backend.models.guardrail_log import GuardrailDecision
from backend.models.hotel_information import HotelInformation
from backend.database.indexes import INDEX_DEFINITIONS as _INDEX_DEFINITIONS


class _PersistenceDocument(Document):
    class Settings:
        use_state_management = False


class AgentDocument(Agent, _PersistenceDocument):
    class Settings:
        name = "agents"
        indexes = _INDEX_DEFINITIONS["agents"]


class AgentStateDocument(AgentState, _PersistenceDocument):
    class Settings:
        name = "agent_states"
        indexes = _INDEX_DEFINITIONS["agent_states"]


class AuditLogDocument(AuditLog, _PersistenceDocument):
    class Settings:
        name = "audit_logs"
        indexes = _INDEX_DEFINITIONS["audit_logs"]


class ChatSessionDocument(ChatSession, _PersistenceDocument):
    class Settings:
        name = "chat_sessions"
        indexes = _INDEX_DEFINITIONS["chat_sessions"]


class ChatWidgetConfigDocument(ChatWidgetConfig, _PersistenceDocument):
    class Settings:
        name = "chatwidget_config"
        indexes = _INDEX_DEFINITIONS["chatwidget_config"]


class GuardrailLogDocument(GuardrailDecision, _PersistenceDocument):
    class Settings:
        name = "guardrail_logs"


class HotelInformationDocument(HotelInformation, _PersistenceDocument):
    deleting: bool = False

    class Settings:
        name = "hotel_information"
        indexes = _INDEX_DEFINITIONS["hotel_information"]


class ChatWidgetConfigPlatformDocument(ChatWidgetConfigDocument):
    """Compatibility model for platform-wide widget config (hotel_id=None)."""


DOCUMENT_MODELS = [
    AgentDocument,
    AgentStateDocument,
    AuditLogDocument,
    ChatSessionDocument,
    ChatWidgetConfigDocument,
    GuardrailLogDocument,
    HotelInformationDocument,
]


def document_dict(document: Document, *, by_alias: bool = True) -> dict[str, Any]:
    if isinstance(document, dict):
        return dict(document)
    data = document.model_dump(by_alias=by_alias, mode="python", exclude_none=False)
    if document.id is not None:
        data["_id"] = document.id
    return data
