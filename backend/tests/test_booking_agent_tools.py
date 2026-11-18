from datetime import date, timedelta
from unittest.mock import AsyncMock

import pytest

from backend.agents.default import booking_agent
from backend.tools.default_agent_tools import booking_agent_tools


def future_stay() -> tuple[str, str]:
    check_in = date.today() + timedelta(days=30)
    return check_in.isoformat(), (check_in + timedelta(days=2)).isoformat()


def valid_summary() -> dict:
    check_in, check_out = future_stay()
    result = booking_agent_tools.prepare_booking_summary(
        hotel_id=42,
        room_type_id=7,
        rate_plan_id=9,
        check_in=check_in,
        check_out=check_out,
        adults=2,
        total_amount="250.00",
        currency_code="eur",
        guest_name="Jane Guest",
        guest_email="jane@example.com",
        guest_phone="+44123456789",
    )
    assert result["success"] is True
    return result["summary"]


def test_prepare_booking_summary_normalizes_and_masks_contact_data():
    summary = valid_summary()

    assert summary["currency_code"] == "EUR"
    assert summary["nights"] == 2
    assert summary["contact"]["guest_email"].startswith("j")
    assert "*" in summary["contact"]["guest_email"]
    assert summary["confirmation_token"]


def test_prepare_booking_summary_rejects_card_data_in_special_requests():
    check_in, check_out = future_stay()

    result = booking_agent_tools.prepare_booking_summary(
        hotel_id=42,
        room_type_id=7,
        rate_plan_id=9,
        check_in=check_in,
        check_out=check_out,
        adults=2,
        total_amount=250,
        special_requests="Please charge card 4111 1111 1111 1111",
    )

    assert result["success"] is False
    assert "card" in result["error"].lower()


@pytest.mark.asyncio
async def test_recheck_booking_requires_both_live_availability_and_rate(monkeypatch):
    check_in, check_out = future_stay()
    availability = AsyncMock(return_value={"success": True, "available": True})
    rate = AsyncMock(return_value={"success": True, "calculation": {"total": 250}})
    monkeypatch.setattr(booking_agent_tools, "check_room_availability", availability)
    monkeypatch.setattr(booking_agent_tools, "calculate_hotel_rate", rate)

    result = await booking_agent_tools.recheck_booking(
        hotel_id=42,
        room_type_id=7,
        rate_plan_id=9,
        check_in=check_in,
        check_out=check_out,
        adults=2,
    )

    assert result["success"] is True
    availability.assert_awaited_once()
    rate.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_booking_requires_unchanged_confirmation_and_reports_contract_gap():
    summary = valid_summary()

    rejected = await booking_agent_tools.create_booking(
        summary, "wrong-token", "session-request-1"
    )
    assert rejected["success"] is False
    assert "confirmed" in rejected["error"]

    result = await booking_agent_tools.create_booking(
        summary, summary["confirmation_token"], "session-request-1"
    )
    assert result["success"] is False
    assert result["error_code"] == "reservation_create_contract_missing"
    assert result["booking"] is None


def test_booking_agent_exports_only_booking_core_tools():
    assert booking_agent.BOOKING_AGENT_NAME == "Booking"
    assert booking_agent.BOOKING_AGENT_TOOLS == (
        booking_agent_tools.prepare_booking_summary,
        booking_agent_tools.recheck_booking,
        booking_agent_tools.create_booking,
    )
