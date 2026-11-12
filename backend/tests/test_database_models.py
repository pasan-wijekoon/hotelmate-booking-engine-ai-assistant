from datetime import datetime, timezone
from decimal import Decimal
from bson import ObjectId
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
    ToolApprovalStatus,
    ChatSession,
    ChatMessage,
    MessageRole,
    AgentState,
    BookingStep,
    PaymentStatus,
    RecoveryStatus,
    AuditLog,
)
from backend.db.indexes import INDEX_DEFINITIONS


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


def test_agent_state_model():
    now = datetime.now(timezone.utc)
    state = AgentState(
        session_id="3fa85f64-5717-4562-b3fc-2c963f66afa6",
        hotel_id=1,
        step=BookingStep.SUMMARY_SHOWN,
        quote_amount=Decimal("150.50"),
        quote_expires_at=now,
        payment_status=PaymentStatus.NONE,
        idempotency_key="idemp_12345",
        recovery_status=RecoveryStatus.NONE,
    )
    assert state.step == BookingStep.SUMMARY_SHOWN
    assert state.quote_amount == Decimal("150.50")
    assert state.idempotency_key == "idemp_12345"


def test_audit_log_model():
    log = AuditLog(
        hotel_id=1,
        action="update_widget_config",
        actor_ip_address="192.168.1.1",
        actor_email_address="admin@hotelmate.app",
    )
    assert log.hotel_id == 1
    assert log.action == "update_widget_config"
    assert isinstance(log.created_at, datetime)


def test_index_definitions_structure():
    assert "chatwidget_config" in INDEX_DEFINITIONS
    assert "agents" in INDEX_DEFINITIONS
    assert "chat_sessions" in INDEX_DEFINITIONS
    assert "agent_states" in INDEX_DEFINITIONS
    assert "audit_logs" in INDEX_DEFINITIONS
    # Ensure users and hotel_policy_index are not present as per requirements
    assert "users" not in INDEX_DEFINITIONS
    assert "hotel_policy_index" not in INDEX_DEFINITIONS
