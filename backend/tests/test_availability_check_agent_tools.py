from unittest.mock import AsyncMock

import pytest

from backend.agents.default import Availability_Check_agent
from backend.tools.default_agent_tools import availability_check_agent_tools


def future_stay():
    from datetime import datetime, timedelta, timezone

    check_in_date = datetime.now(timezone.utc).date() + timedelta(days=30)
    check_out_date = check_in_date + timedelta(days=2)
    return check_in_date.isoformat(), check_out_date.isoformat()


@pytest.mark.asyncio
async def test_check_room_availability_calls_room_type_first_then_full_house(monkeypatch):
    check_in, check_out = future_stay()
    from datetime import date, timedelta

    first_night = date.fromisoformat(check_in)
    second_night = first_night + timedelta(days=1)
    room_fetch = AsyncMock(return_value=[
        {
            "hotelID": 42,
            "hotelRoomTypeID": 7,
            "dt": f"{check_in}T00:00:00",
            "noOfRooms": 3,
            "sold": 1,
        },
        {
            "hotelID": 42,
            "hotelRoomTypeID": 7,
            "dt": f"{second_night.isoformat()}T00:00:00",
            "noOfRooms": 3,
            "sold": 2,
        },
    ])
    full_fetch = AsyncMock(return_value=[
        {
            "hotelID": 42,
            "dt": f"{check_in}T00:00:00",
            "noOfRooms": 10,
            "sold": 4,
            "available": 6,
        },
        {
            "hotelID": 42,
            "dt": f"{second_night.isoformat()}T00:00:00",
            "noOfRooms": 10,
            "sold": 5,
            "available": 5,
        },
    ])
    monkeypatch.setattr(
        availability_check_agent_tools,
        "fetch_room_type_availability",
        room_fetch,
    )
    monkeypatch.setattr(
        availability_check_agent_tools,
        "fetch_full_house_availability",
        full_fetch,
    )

    result = await availability_check_agent_tools.check_room_availability(
        hotel_id=42,
        check_in=check_in,
        check_out=check_out,
        room_type_id=7,
    )

    assert result["success"] is True
    assert result["available"] is True
    assert room_fetch.await_count == 1
    assert full_fetch.await_count == 1


@pytest.mark.asyncio
async def test_room_type_unavailable_stops_before_full_house(monkeypatch):
    check_in, check_out = future_stay()
    from datetime import date, timedelta

    second_night = date.fromisoformat(check_in) + timedelta(days=1)
    room_fetch = AsyncMock(return_value=[
        {
            "hotelID": 42,
            "hotelRoomTypeID": 7,
            "dt": f"{check_in}T00:00:00",
            "noOfRooms": 1,
            "sold": 1,
        },
        {
            "hotelID": 42,
            "hotelRoomTypeID": 7,
            "dt": f"{second_night.isoformat()}T00:00:00",
            "noOfRooms": 2,
            "sold": 0,
        },
    ])
    full_fetch = AsyncMock()
    monkeypatch.setattr(
        availability_check_agent_tools,
        "fetch_room_type_availability",
        room_fetch,
    )
    monkeypatch.setattr(
        availability_check_agent_tools,
        "fetch_full_house_availability",
        full_fetch,
    )

    result = await availability_check_agent_tools.check_room_availability(
        hotel_id=42,
        check_in=check_in,
        check_out=check_out,
        room_type_id=7,
    )

    assert result["success"] is True
    assert result["available"] is False
    assert result["reason"] == "room_type_unavailable"
    assert full_fetch.await_count == 0


@pytest.mark.asyncio
async def test_missing_room_type_date_coverage_stops_before_full_house(monkeypatch):
    check_in, check_out = future_stay()
    room_fetch = AsyncMock(return_value=[
        {
            "hotelID": 42,
            "hotelRoomTypeID": 7,
            "dt": f"{check_in}T00:00:00",
            "noOfRooms": 2,
            "sold": 0,
        },
    ])
    full_fetch = AsyncMock()
    monkeypatch.setattr(
        availability_check_agent_tools,
        "fetch_room_type_availability",
        room_fetch,
    )
    monkeypatch.setattr(
        availability_check_agent_tools,
        "fetch_full_house_availability",
        full_fetch,
    )

    result = await availability_check_agent_tools.check_room_availability(
        42,
        check_in,
        check_out,
        7,
    )

    assert result["success"] is False
    assert result["available"] is False
    assert "missing_dates" in result
    assert full_fetch.await_count == 0


@pytest.mark.asyncio
async def test_invalid_stay_dates_are_rejected_without_pms_calls(monkeypatch):
    room_fetch = AsyncMock()
    full_fetch = AsyncMock()
    monkeypatch.setattr(
        availability_check_agent_tools,
        "fetch_room_type_availability",
        room_fetch,
    )
    monkeypatch.setattr(
        availability_check_agent_tools,
        "fetch_full_house_availability",
        full_fetch,
    )

    result = await availability_check_agent_tools.check_room_availability(
        hotel_id=42,
        check_in="2026-12-03",
        check_out="2026-12-02",
        room_type_id=7,
    )

    assert result["success"] is False
    assert "check_out" in result["error"]
    assert room_fetch.await_count == 0
    assert full_fetch.await_count == 0


def test_availability_agent_exports_tools():
    assert Availability_Check_agent.AVAILABILITY_CHECK_AGENT_NAME == "Availability Check"
    assert Availability_Check_agent.AVAILABILITY_CHECK_AGENT_TOOLS == (
        availability_check_agent_tools.check_room_availability,
    )
