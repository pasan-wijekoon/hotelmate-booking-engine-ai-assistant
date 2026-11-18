from datetime import date, timedelta
from unittest.mock import AsyncMock

import pytest

from backend.agents.default import payment_agent
from backend.tools.default_agent_tools import booking_agent_tools, payment_agent_tools


def valid_summary() -> dict:
    check_in = date.today() + timedelta(days=30)
    result = booking_agent_tools.prepare_booking_summary(
        hotel_id=42,
        room_type_id=7,
        rate_plan_id=9,
        check_in=check_in.isoformat(),
        check_out=(check_in + timedelta(days=2)).isoformat(),
        adults=2,
        total_amount="250.00",
        currency_code="eur",
    )
    assert result["success"] is True
    return result["summary"]


@pytest.mark.asyncio
async def test_create_payplus_session_matches_previous_payload(monkeypatch):
    ipg = AsyncMock(return_value=[{"ipgName": "PayPlus", "isIPGActive": True}])
    create = AsyncMock(return_value="https://payplus.example/checkout/123")
    monkeypatch.setattr(payment_agent_tools, "fetch_hotel_ipg", ipg)
    monkeypatch.setattr(payment_agent_tools, "create_payplus_payment_session", create)
    summary = valid_summary()

    result = await payment_agent_tools.create_payplus_session(
        summary,
        summary["confirmation_token"],
        "RES-123",
        "https://hotel.example/payment-return",
        {"firstname": "Jane", "email": "jane@example.com"},
    )

    assert result["success"] is True
    assert result["payment_url"] == "https://payplus.example/checkout/123"
    payload = create.await_args.args[0]
    assert payload["hotelId"] == 42
    assert payload["orderId"] == "RES-123"
    assert payload["currency"] == "EUR"
    assert payload["customerInfo"]["firstname"] == "Jane"
    ipg.assert_awaited_once_with(42)


@pytest.mark.asyncio
async def test_create_payplus_session_requires_confirmation():
    summary = valid_summary()
    result = await payment_agent_tools.create_payplus_session(
        summary, "wrong-token", "RES-123", "https://hotel.example/return"
    )
    assert result["success"] is False
    assert "confirmed" in result["error"]


@pytest.mark.asyncio
async def test_create_payplus_session_rejects_card_data():
    summary = valid_summary()
    result = await payment_agent_tools.create_payplus_session(
        summary,
        summary["confirmation_token"],
        "RES-123",
        "https://hotel.example/return",
        {"card_number": "4111111111111111"},
    )
    assert result["success"] is False
    assert "card" in result["error"].lower()


@pytest.mark.asyncio
async def test_create_payplus_session_reports_missing_gateway(monkeypatch):
    monkeypatch.setattr(payment_agent_tools, "fetch_hotel_ipg", AsyncMock(return_value=[]))
    result = await payment_agent_tools.create_payplus_session(
        valid_summary(),
        valid_summary()["confirmation_token"],
        "RES-123",
        "https://hotel.example/return",
    )
    assert result["success"] is False
    assert "configured" in result["error"]


def test_payment_agent_exports_only_session_creation():
    assert payment_agent.PAYMENT_AGENT_NAME == "Payment"
    assert payment_agent.PAYMENT_AGENT_TOOLS == (
        payment_agent_tools.create_payplus_session,
    )
