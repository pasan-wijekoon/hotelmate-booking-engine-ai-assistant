from backend.agents.default import payment_agent
from backend.tools.default_agent_tools import payment_agent_tools
from backend.tools.default_agent_tools.common import SessionContext


def test_payment_agent_exposes_context_bound_payment_tools():
    assert payment_agent.PAYMENT_AGENT_NAME == "Payment"
    assert "Never infer success from a browser redirect" in payment_agent.PAYMENT_AGENT_INSTRUCTIONS
    assert "confirm_payment_completion" not in payment_agent.PAYMENT_AGENT_INSTRUCTIONS
    tools = payment_agent_tools.build_tools(SessionContext(hotel_id=42, session_id="payment-test"))
    assert [tool.name for tool in tools] == [
        "check_payment_gateways",
        "create_payment_link",
    ]
