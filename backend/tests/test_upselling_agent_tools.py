from unittest.mock import AsyncMock

import pytest

from backend.tools.default_agent_tools import upselling_agent_tools as Upselling_agent_tools


@pytest.mark.asyncio
async def test_offer_hotel_packages_filters_hotel_minimum_stay_and_inactive(monkeypatch):
    packages = [
        {
            "packageID": 11,
            "hotelId": 42,
            "finAct": False,
            "packageCode": "BREAKFAST",
            "packageType": "Meal",
            "description": "Daily breakfast",
            "price": 25,
            "currencyCode": "USD",
            "minStay": 2,
        },
        {
            "packageID": 12,
            "hotelId": 42,
            "finAct": False,
            "packageCode": "SPA",
            "packageType": "Spa",
            "description": "Spa treatment",
            "price": 80,
            "currencyCode": "USD",
            "minStay": 3,
        },
        {
            "packageID": 13,
            "hotelId": 99,
            "finAct": False,
            "packageCode": "OTHER",
            "price": 10,
        },
        {
            "packageID": 14,
            "hotelId": 42,
            "finAct": True,
            "packageCode": "INACTIVE",
            "price": 10,
        },
    ]
    monkeypatch.setattr(
        Upselling_agent_tools,
        "fetch_hotel_packages",
        AsyncMock(return_value=[item for item in packages if item["hotelId"] == 42 and not item["finAct"]]),
    )

    result = await Upselling_agent_tools.offer_hotel_packages(
        hotel_id=42,
        stay_nights=2,
    )

    assert result["success"] is True
    assert [item["package_id"] for item in result["packages"]] == [11]


@pytest.mark.asyncio
async def test_select_hotel_package_requires_live_pms_package(monkeypatch):
    monkeypatch.setattr(
        Upselling_agent_tools,
        "fetch_hotel_packages",
        AsyncMock(return_value=[{
            "packageID": 11,
            "hotelId": 42,
            "finAct": False,
            "packageCode": "BREAKFAST",
            "price": 25,
            "currencyCode": "USD",
        }]),
    )

    result = await Upselling_agent_tools.select_hotel_package(42, 11)

    assert result["success"] is True
    assert result["selected"]["package_id"] == 11
    assert result["confirmed_in_booking"] is False


@pytest.mark.asyncio
async def test_select_hotel_package_rejects_package_for_another_hotel(monkeypatch):
    monkeypatch.setattr(
        Upselling_agent_tools,
        "fetch_hotel_packages",
        AsyncMock(return_value=[]),
    )

    result = await Upselling_agent_tools.select_hotel_package(42, 13)

    assert result["success"] is False
    assert result["selected"] is None


@pytest.mark.asyncio
async def test_remove_hotel_package_is_unconfirmed():
    result = await Upselling_agent_tools.remove_hotel_package(11)

    assert result["success"] is True
    assert result["removed_package_id"] == 11
    assert result["confirmed_in_booking"] is False