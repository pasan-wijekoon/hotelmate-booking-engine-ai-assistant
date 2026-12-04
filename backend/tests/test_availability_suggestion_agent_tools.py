from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.tools.default_agent_tools import availability_suggestion_agent_tools as suggestion_tools
from backend.tools.default_agent_tools.common import success_envelope


@pytest.mark.asyncio
async def test_suggestion_search_stops_at_three_round_limit(monkeypatch):
    monkeypatch.setattr(suggestion_tools, "_current_round", AsyncMock(return_value=3))
    room_search = AsyncMock()
    monkeypatch.setattr(suggestion_tools, "get_available_room_types_with_rates", room_search)

    result = await suggestion_tools.search_availability_suggestions(
        check_in="2026-12-01",
        check_out="2026-12-03",
        adults=2,
        hotel_id=42,
        session_id="round-limit",
    )

    assert result["success"] is False
    assert result["error"]["code"] == "suggestion_round_limit"
    room_search.assert_not_awaited()


@pytest.mark.asyncio
async def test_suggestion_search_does_not_change_booking_selection(monkeypatch):
    monkeypatch.setattr(suggestion_tools, "_current_round", AsyncMock(return_value=0))
    monkeypatch.setattr(
        suggestion_tools,
        "get_available_room_types_with_rates",
        AsyncMock(return_value=success_envelope({"room_types": []})),
    )
    pms = SimpleNamespace(get_hotel_room_types=AsyncMock(return_value=[]))

    result = await suggestion_tools.search_availability_suggestions(
        check_in="2026-12-01",
        check_out="2026-12-03",
        adults=2,
        room_type_id=7,
        residency="foreign",
        hotel_id=42,
        session_id="no-selection",
        pms=pms,
    )

    assert result["success"] is True
    assert result["data"]["no_match"] is True
    assert result["state_writes"] == {"availability_suggestion_round": 1}
    assert not {"check_in", "check_out", "room_type_id"}.intersection(result["state_writes"])


@pytest.mark.asyncio
async def test_suggestion_requires_explicit_guest_confirmation(monkeypatch):
    current_state = SimpleNamespace(
        shared=SimpleNamespace(availability_suggestion_round=1)
    )
    monkeypatch.setattr(
        suggestion_tools.default_state_service,
        "get_state",
        AsyncMock(return_value=current_state),
    )
    revalidate = AsyncMock()
    monkeypatch.setattr(suggestion_tools, "_search", revalidate)

    result = await suggestion_tools.confirm_suggested_option(
        option_id="option-1",
        guest_confirmed=False,
        check_in="2026-12-01",
        check_out="2026-12-03",
        adults=2,
        hotel_id=42,
        session_id="confirmation-required",
    )

    assert result["success"] is False
    assert result["error"]["code"] == "guest_confirmation_required"
    assert "state_writes" not in result
    revalidate.assert_not_awaited()


@pytest.mark.asyncio
async def test_suggestion_records_option_only_after_confirmation(monkeypatch):
    option = {
        "option_id": "option-1",
        "room_type_id": 8,
        "check_in": "2026-12-02",
        "check_out": "2026-12-04",
        "adults": 2,
        "children": 0,
    }
    monkeypatch.setattr(
        suggestion_tools.default_state_service,
        "get_state",
        AsyncMock(return_value=SimpleNamespace(
            shared=SimpleNamespace(availability_suggestion_round=1)
        )),
    )
    revalidate = AsyncMock(return_value=success_envelope({"options": [option]}))
    monkeypatch.setattr(suggestion_tools, "_search", revalidate)
    monkeypatch.setattr(
        suggestion_tools,
        "check_room_availability",
        AsyncMock(return_value={"success": True, "available": True}),
    )

    result = await suggestion_tools.confirm_suggested_option(
        option_id="option-1",
        guest_confirmed=True,
        check_in="2026-12-01",
        check_out="2026-12-03",
        adults=2,
        hotel_id=42,
        session_id="accepted-option",
    )

    assert result["success"] is True
    assert result["data"]["confirmed"] is True
    assert result["state_writes"] == {
        "check_in": "2026-12-02",
        "check_out": "2026-12-04",
        "adults": 2,
        "children": 0,
        "room_type_id": 8,
    }
    assert revalidate.await_args.kwargs["track_round"] is False
