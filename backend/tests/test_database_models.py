from decimal import Decimal

from bson import ObjectId
from bson.decimal128 import Decimal128
import pytest
from pydantic import ValidationError

from backend.models import (
    PyObjectId,
    WidgetTheme,
    RecommendationChip,
    ChatWidgetConfig,
    Agent,
    AgentType,
    AgentStatus,
    AgentTool,
    DefaultAgent,
    DefaultAgentTool,
    ToolApprovalStatus,
    ChatSession,
    ChatMessage,
    MessageRole,
)
from backend.database.indexes import INDEX_DEFINITIONS, create_indexes
from backend.models.agent_state import AgentState, BookingFlow


def test_pyobject_id_validation():
    valid_id_str = str(ObjectId())
    
    class TestDoc(ChatWidgetConfig):
        pass

    doc = TestDoc(_id=ObjectId(valid_id_str))
    assert str(doc.id) == valid_id_str

    doc2 = TestDoc(_id=valid_id_str)
    assert isinstance(doc2.id, ObjectId)
    assert str(doc2.id) == valid_id_str

    with pytest.raises(ValidationError):
        TestDoc(_id="not-a-valid-object-id")


def test_chatwidget_config_model():
    theme = WidgetTheme(
        brand_color="#123456",
        text_color="#000000",
    )
    chip = RecommendationChip(
        chip_text="What are check-in times?",
        sort_order=1,
        is_active=True,
    )
    config = ChatWidgetConfig(
        hotel_id=10,
        logo_url="https://example.com/logo.png",
        theme=theme,
        chips=[chip],
    )
    assert config.hotel_id == 10
    assert config.theme.brand_color == "#123456"
    assert len(config.chips) == 1
    assert config.chips[0].chip_text == "What are check-in times?"


def test_agent_model_and_tool_uniqueness():
    tool1 = AgentTool(
        tool_name="check_availability",
        tool_description="Check room availability",
        function_location="tools.pms.check_availability",
        approval_status=ToolApprovalStatus.APPROVED,
    )
    agent = Agent(
        hotel_id=1,
        agent_type=AgentType.SPECIALIZED,
        name="Booking Agent",
        description="Handles guest bookings",
        instructions="You are a helpful booking agent.",
        status=AgentStatus.LIVE,
        tools=[tool1],
    )
    assert agent.name == "Booking Agent"
    assert len(agent.tools) == 1
    # Verify location field does not exist on Agent
    assert not hasattr(agent, "location")
    assert "location" not in Agent.model_fields

    # Test duplicate tool names raise ValidationError
    tool2 = AgentTool(
        tool_name="check_availability",
        tool_description="Duplicate tool",
        function_location="tools.pms.check_availability",
    )
    with pytest.raises(ValidationError):
        Agent(
            hotel_id=1,
            agent_type=AgentType.SPECIALIZED,
            name="Invalid Agent",
            description="Agent with duplicate tool names",
            instructions="Test",
            tools=[tool1, tool2],
        )


def test_default_agent_models_are_platform_scoped():
    tool = DefaultAgentTool(
        tool_name="search_policy",
        tool_description="Search hotel policies",
        function_location="tools.policy.search",
    )
    agent = DefaultAgent(
        name="Policy Agent",
        description="Answers policy questions",
        instructions="Help guests.",
        tools=[tool],
    )
    assert agent.hotel_id is None
    assert agent.agent_type == AgentType.DEFAULT
    assert isinstance(agent.tools[0], DefaultAgentTool)
    with pytest.raises(ValidationError):
        DefaultAgent(
            hotel_id=4,
            name="Invalid",
            description="Invalid scope",
            instructions="Test",
        )


def test_chat_session_model():
    msg = ChatMessage(
        role=MessageRole.GUEST,
        content="I want to book a deluxe room",
    )
    session = ChatSession(
        session_id="3fa85f64-5717-4562-b3fc-2c963f66afa6",
        hotel_id=1,
        messages=[msg],
    )
    assert session.session_id == "3fa85f64-5717-4562-b3fc-2c963f66afa6"
    assert session.hotel_id == 1
    assert len(session.messages) == 1
    assert session.messages[0].role == MessageRole.GUEST


def test_index_definitions_structure():
    assert "chatwidget_config" in INDEX_DEFINITIONS
    assert "agents" in INDEX_DEFINITIONS
    assert "chat_sessions" in INDEX_DEFINITIONS
    assert "agent_states" in INDEX_DEFINITIONS
    assert "audit_logs" in INDEX_DEFINITIONS
    # Ensure users and hotel_policy_index are not present as per requirements
    assert "users" not in INDEX_DEFINITIONS
    assert "hotel_policy_index" not in INDEX_DEFINITIONS


def test_booking_flow_accepts_mongo_decimal128():
    flow = BookingFlow.model_validate({
        "quote_amount": Decimal128("488.00"),
    })

    assert flow.quote_amount == Decimal("488.00")
    state = AgentState.model_validate({
        "hotel_id": 1,
        "session_id": "decimal128-session",
        "booking_flow": {
            "quote_amount": Decimal128("488.00"),
        },
    })
    assert state.booking_flow.quote_amount == Decimal("488.00")


def test_agent_state_idempotency_index_uses_partial_filter():
    index = next(
        index
        for index in INDEX_DEFINITIONS["agent_states"]
        if index.document["name"] == "idx_agent_states_hotel_idempotency_unique"
    )

    assert index.document["partialFilterExpression"] == {
        "booking_flow.idempotency_key": {"$type": "string", "$gt": ""}
    }
    assert "sparse" not in index.document


@pytest.mark.asyncio
async def test_create_indexes_replaces_stale_agent_state_idempotency_index():
    class Collection:
        def __init__(self):
            self.dropped = []
            self.created = []

        async def index_information(self):
            return {
                "idx_agent_states_hotel_idempotency_unique": {
                    "key": [("hotel_id", 1), ("idempotency_key", 1)]
                }
            }

        async def drop_index(self, name):
            self.dropped.append(name)

        async def create_indexes(self, indexes):
            self.created.append(indexes)
            return [index.document["name"] for index in indexes]

    collections = {}

    class Database:
        def __getitem__(self, name):
            return collections.setdefault(name, Collection())

    await create_indexes(Database())

    state_collection = collections["agent_states"]
    assert state_collection.dropped == ["idx_agent_states_hotel_idempotency_unique"]
    assert len(state_collection.created) == 1


@pytest.mark.asyncio
async def test_create_indexes_replaces_legacy_agents_index_name():
    class Collection:
        def __init__(self):
            self.dropped = []
            self.created = []

        async def index_information(self):
            return {
                "idx_agents_hotel_id_name_unique": {
                    "key": [("hotel_id", 1), ("name", 1)],
                    "unique": True,
                }
            }

        async def drop_index(self, name):
            self.dropped.append(name)

        async def create_indexes(self, indexes):
            self.created.append(indexes)
            return [index.document["name"] for index in indexes]

    collections = {}

    class Database:
        def __getitem__(self, name):
            return collections.setdefault(name, Collection())

    await create_indexes(Database())

    agents_collection = collections["agents"]
    assert agents_collection.dropped == ["idx_agents_hotel_id_name_unique"]
    assert len(agents_collection.created) == 1


@pytest.mark.asyncio
async def test_create_indexes_replaces_recovery_index_with_nested_key():
    class Collection:
        def __init__(self):
            self.dropped = []
            self.created = []

        async def index_information(self):
            return {
                "idx_agent_states_hotel_recovery": {
                    "key": [("hotel_id", 1), ("recovery_status", 1)],
                }
            }

        async def drop_index(self, name):
            self.dropped.append(name)

        async def create_indexes(self, indexes):
            self.created.append(indexes)
            return [index.document["name"] for index in indexes]

    collections = {}

    class Database:
        def __getitem__(self, name):
            return collections.setdefault(name, Collection())

    await create_indexes(Database())

    state_collection = collections["agent_states"]
    assert state_collection.dropped == ["idx_agent_states_hotel_recovery"]
    assert len(state_collection.created) == 1


def test_document_id_types_are_accepted_by_beanie_insert():
    """Beanie's insert() runs extract_id_class() on the id field type; it must not raise."""
    from beanie.odm.utils.pydantic import get_field_type
    from beanie.odm.utils.typing import extract_id_class

    from backend.models.documents import (
        AgentDocument,
        AgentStateDocument,
        AuditLogDocument,
        ChatSessionDocument,
        ChatWidgetConfigDocument,
    )

    for doc in (AgentDocument, AgentStateDocument, AuditLogDocument, ChatSessionDocument, ChatWidgetConfigDocument):
        assert isinstance(extract_id_class(get_field_type(doc.model_fields["id"])), type)