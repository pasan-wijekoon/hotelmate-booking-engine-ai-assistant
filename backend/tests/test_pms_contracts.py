"""Contract tests against saved PMS response fixtures + schema drift detection."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from backend.authentication import PmsAuthenticator
from backend.core.context import session_context
from backend.gateway import ActionGate, EgressPolicy, OutboundGateway
from backend.helpers import (
    PmsHelperClient,
    calculate_rate,
    get_exchange_rate,
    get_hotel_profile,
    get_ibe_config,
    get_meal_plans_and_countries,
    get_min_stay,
    get_packages,
    get_rate_plans,
    get_room_availability,
    get_room_types_and_images,
)
from tests.test_action_gate import Store

FIXTURES = Path(__file__).parent / "fixtures" / "pms"


def _load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


async def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


def _fixture_router(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    routes = {
        "/api/ibe/hotels/by-guid/11111111-2222-3333-4444-555555555555": "hotel_profile.json",
        "/api/ibeconfig/hotel/42": "ibe_config.json",
        "/api/hotelroomtype/hotel/guid/11111111-2222-3333-4444-555555555555": "room_types.json",
        "/api/hotelroomtypeimage/hotel/42": "room_type_images.json",
        "/api/ibe/room-type-availability": "room_availability.json",
        "/api/minstay": "min_stay.json",
        "/api/hotelrateplans/hotel/guid/11111111-2222-3333-4444-555555555555": "rate_plans.json",
        "/api/mealplan": "meal_plans.json",
        "/api/country/countries-active-for-sale": "countries.json",
        "/api/hotelrateplans/calculate-rate": "calculate_rate.json",
        "/api/package": "packages.json",
        "/api/currency/exchange-rate": "exchange_rate.json",
        "/api/reservation/status-codes": "status_codes.json",
    }
    filename = routes.get(path)
    if filename is None:
        return httpx.Response(404, json={"error": f"unmatched {path}"})
    return httpx.Response(200, json=_load(filename))


def _client(handler=_fixture_router) -> PmsHelperClient:
    gateway = OutboundGateway(
        EgressPolicy(["https://pms.example"]),
        resolver=_public_dns,
        transport=httpx.MockTransport(handler),
    )
    auth = PmsAuthenticator(gateway, "https://pms.example", "svc", "secret")
    auth._token = "tok"
    return PmsHelperClient(auth, ActionGate(Store()), "https://pms.example")


@pytest.mark.asyncio
async def test_all_read_helpers_and_status_codes_against_saved_fixtures() -> None:
    client = _client()
    await client.load_status_codes()
    assert client.status_codes.is_ready is True
    assert client.status_codes.require_status("Tentative") == (1, "Tentative")
    assert client.status_codes.require_status("Paid") == (2, "Paid")

    guid = "11111111-2222-3333-4444-555555555555"
    with session_context(42, "s-contract", "trace-c", hotel_guid=guid):
        prof = (await get_hotel_profile(client, "backend")).data
        assert prof.hotel_id == 42
        assert prof.currency == "LKR"
        assert prof.notification_emails == ("desk@serendib.example", "manager@serendib.example")

        ibe = (await get_ibe_config(client, "backend")).data
        assert ibe.cutoff_days == 2

        rts = (await get_room_types_and_images(client, "backend")).data
        assert len(rts) == 1  # finAct=True room type skipped
        assert rts[0].room_type_id == 101
        assert len(rts[0].images) == 1

        avail = (await get_room_availability(client, "backend")).data
        assert len(avail) == 2
        assert avail[0].free_rooms == 6

        ms = (await get_min_stay(client, "backend")).data
        assert len(ms) == 1 and ms[0].min_stay == 2

        rps = (await get_rate_plans(client, "backend")).data
        assert len(rps) == 1  # top-level finAct=True skipped; nested finAct ignored
        assert rps[0].rate_plan_id == 201
        assert "SECRET-BANK-999" not in repr(rps[0])

        mc = (await get_meal_plans_and_countries(client, "backend")).data
        assert len(mc["meal_plans"]) == 2
        assert len(mc["countries"]) == 2

        calc = (
            await calculate_rate(
                client,
                "backend",
                rate_plan_id=201,
                room_type_id=101,
                meal_plan_id=2,
                currency_code="LKR",
                start_date=date(2026, 12, 20),
                end_date=date(2026, 12, 22),
                adults=2,
                children=1,
            )
        ).data
        assert calc.quotable is True
        assert calc.total == Decimal("73000.0")

        pkgs = (await get_packages(client, "backend")).data
        assert len(pkgs) == 1
        assert pkgs[0].sales_acc_id == 4010

        fx = (
            await get_exchange_rate(
                client, "backend", base_currency="USD", target_currency="LKR"
            )
        ).data
        assert fx == Decimal("300.5")


def test_fixture_schema_drift_detection() -> None:
    """Detect breaking schema drift in saved PMS contract fixtures."""
    rate_plans = _load("rate_plans.json")
    assert isinstance(rate_plans, list) and len(rate_plans) >= 1
    for plan in rate_plans:
        assert {"hotelRatePlanID", "title", "roomTypeID", "mealPlanID", "finAct"} <= plan.keys()

    packages = _load("packages.json")
    assert all("salesAccId" in p for p in packages)

    status_codes = _load("status_codes.json")
    names = {row["reservationStatus"] for row in status_codes}
    assert {"Tentative", "Paid"} <= names

    calc = _load("calculate_rate.json")
    assert "dailyRates" in calc and isinstance(calc["dailyRates"], list)
    for row in calc["dailyRates"]:
        assert {"date", "rate", "childRate"} <= row.keys()
