"""Tests for Phase 2 helper correctness rules (D-115, D-117, D-120, D-121, D-124)."""

import json
from datetime import date
from decimal import Decimal

import httpx
import pytest

from backend.authentication import PmsAuthenticator
from backend.core.context import session_context
from backend.gateway import ActionGate, EgressPolicy, OutboundGateway, WriteTarget
from backend.gateway.facts import (
    Approval,
    ApprovalSource,
    OrderFacts,
    PaymentResult,
    Reservation,
    ReservationStatus,
    Summary,
    Upsell,
)
from backend.helpers import (
    HelperError,
    PmsHelperClient,
    calculate_rate,
    create_reservation,
    get_meal_plans_and_countries,
    get_rate_plans,
    post_charge,
    set_reservation_paid,
)
from tests.test_action_gate import Store


async def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


def _make_client(handler, *, paid_write_enabled: bool = False, store=None) -> PmsHelperClient:
    gateway = OutboundGateway(
        EgressPolicy(["https://pms.example"]),
        resolver=_public_dns,
        transport=httpx.MockTransport(handler),
    )
    auth = PmsAuthenticator(gateway, "https://pms.example", "svc", "secret")
    auth._token = "tok"
    gate = ActionGate(store or Store(), paid_write_enabled=paid_write_enabled)
    return PmsHelperClient(auth, gate, "https://pms.example")


@pytest.mark.asyncio
async def test_rate_plans_skips_top_level_finact_and_drops_hotel_master_d117() -> None:
    payload = [
        {
            "hotelRatePlanID": 101,
            "title": "Active Plan",
            "roomTypeID": 1,
            "mealPlanID": 2,
            "rateCodeID": 3,
            "currencyCode": "LKR",
            "childRate": 2000,
            "minStay": 1,
            "finAct": False,
            "hotelMaster": {
                "finAct": True,
                "bankAccountNo": "SECRET-123",
            },
            "hotelRoomType": {"finAct": True},
            "hotelRates": [{"rateDate": "2026-12-20", "adultRate": 15000}],
        },
        {
            "hotelRatePlanID": 102,
            "title": "Inactive Plan",
            "roomTypeID": 1,
            "mealPlanID": 2,
            "rateCodeID": 4,
            "finAct": True,
            "hotelMaster": {"finAct": False, "bankAccountNo": "SECRET-456"},
        },
    ]

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    client = _make_client(handler)
    with session_context(1, "s1", "t1", hotel_guid="g-1"):
        res = await get_rate_plans(client, "backend")

    assert len(res.data) == 1
    assert res.data[0].rate_plan_id == 101
    assert "SECRET-123" not in repr(res.data[0])


@pytest.mark.asyncio
async def test_rate_plans_parses_single_dict_response() -> None:
    single = {
        "hotelRatePlanID": 55,
        "title": "Single Object Plan",
        "roomTypeID": 1,
        "mealPlanID": 1,
        "rateCodeID": 1,
        "finAct": False,
        "hotelMaster": {"bankAccountNo": "SECRET"},
    }
    client = _make_client(lambda _req: httpx.Response(200, json=single))
    with session_context(1, "s1", "t1", hotel_guid="g-1"):
        res = await get_rate_plans(client, "backend")
    assert len(res.data) == 1
    assert res.data[0].rate_plan_id == 55


@pytest.mark.asyncio
async def test_calculate_rate_child_pricing_d121() -> None:
    seen_params: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_params.append(dict(request.url.params))
        return httpx.Response(
            200,
            json={
                "currencyCode": "LKR",
                "dailyRates": [
                    {"date": "2026-12-20", "rate": 10000, "childRate": 2500, "childTotal": 0},
                    {"date": "2026-12-21", "rate": 10000, "childRate": 2500, "childTotal": 4000},
                ],
            },
        )

    client = _make_client(handler)
    with session_context(1, "s1", "t1", hotel_guid="g-1"):
        res = await calculate_rate(
            client,
            "backend",
            rate_plan_id=101,
            room_type_id=1,
            meal_plan_id=2,
            currency_code="LKR",
            start_date=date(2026, 12, 20),
            end_date=date(2026, 12, 22),
            adults=2,
            children=2,
        )

    assert seen_params[0]["paxCount"] == "2"  # Adults only (D-121)
    assert res.data.quotable is True
    # Night 1: 10000 + (2500 * 2) = 15000; Night 2: 10000 + 4000 (childTotal > 0) = 14000
    assert res.data.total == Decimal("29000")
    assert len(res.prices) == 1


@pytest.mark.asyncio
async def test_calculate_rate_unquotable_when_child_rate_missing() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "currencyCode": "LKR",
                "dailyRates": [
                    {"date": "2026-12-20", "rate": 10000, "childRate": 0, "childTotal": 0},
                ],
            },
        )

    client = _make_client(handler)
    with session_context(1, "s1", "t1", hotel_guid="g-1"):
        res = await calculate_rate(
            client,
            "backend",
            rate_plan_id=101,
            room_type_id=1,
            meal_plan_id=2,
            currency_code="LKR",
            start_date=date(2026, 12, 20),
            end_date=date(2026, 12, 21),
            adults=2,
            children=1,
        )

    assert res.data.quotable is False
    assert res.data.unquotable_reason == "CHILD_RATE_MISSING"
    assert res.prices == ()


@pytest.mark.asyncio
async def test_status_codes_block_booking_when_missing_and_send_exact_name() -> None:
    sent_bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/reservation/status-codes":
            return httpx.Response(
                200,
                json=[
                    {"reservationStatusID": 1, "reservationStatus": "Tentative"},
                    {"reservationStatusID": 2, "reservationStatus": "Paid"},
                ],
            )
        if request.url.path == "/api/reservation/900/status":
            sent_bodies.append(request.content)
            return httpx.Response(200, json={"reservationID": 900, "status": "Paid"})
        if request.url.path == "/api/reservation/900":
            return httpx.Response(200, json={"reservationID": 900, "status": "Paid"})
        return httpx.Response(404)

    store = Store(
        reservation=Reservation(900, ReservationStatus.TENTATIVE),
        payment_result=PaymentResult(True, 900, Decimal("150.00"), "USD", "s1"),
    )
    client = _make_client(handler, paid_write_enabled=True, store=store)

    # Before status codes are loaded, booking is blocked (D-115).
    with session_context(1, "s1", "t1"):
        with pytest.raises(HelperError) as exc:
            await create_reservation(client, "booking", order_reference="ord-1")
        assert exc.value.code == "MISSING_STATUS_CODE"

    await client.load_status_codes()
    assert client.status_codes.is_ready is True

    with session_context(1, "s1", "t1"):
        res = await set_reservation_paid(client, "booking", order_reference="ord-1")
    assert res.data["status"] == "Paid"
    assert json.loads(sent_bodies[0].decode()) == "Paid"


@pytest.mark.asyncio
async def test_post_charge_uses_sales_acc_id_and_zero_tax_d124() -> None:
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content.decode()))
        return httpx.Response(200, json={"chargeId": 888})

    upsell = Upsell("701", Decimal("12000.00"), "LKR", 4010, "Package: Airport Pickup (Qty: 1)")
    summary = Summary("sum-1", 2, Decimal("150.00"), "USD", {"rooms": ["DLX"]}, (upsell,), rechecked_version=2)
    store = Store(
        summary=summary,
        approval=Approval("sum-1", 2, ApprovalSource.WIDGET_BUTTON, 1, "s1", "evt-1"),
        reservation=Reservation(900, ReservationStatus.PAID, 10, 20, 30, "HM42"),
    )
    client = _make_client(handler, store=store)
    with session_context(1, "s1", "t1", hotel_code="HM42"):
        res = await post_charge(
            client,
            "booking",
            order_reference="ord-1",
            package_id="701",
            tran_date="2026-12-20T00:00:00+00:00",
        )

    assert res.data["chargeId"] == 888
    assert captured[0]["accountId"] == 4010
    assert captured[0]["tranTypeId"] == 1
    assert captured[0]["tax1"] == 0
    assert captured[0]["createdBy"] == "IBE"


@pytest.mark.asyncio
async def test_country_list_is_cached_across_sessions_to_prevent_429() -> None:
    country_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal country_calls
        if request.url.path == "/api/mealplan":
            return httpx.Response(200, json=[{"mealPlanID": 1, "mealPlan": "RO", "shortCode": "RO"}])
        if request.url.path == "/api/country/countries-active-for-sale":
            country_calls += 1
            return httpx.Response(
                200,
                json=[{"countryId": 1, "country": "Sri Lanka", "dialCode": "+94", "flagCode": "LK"}],
            )
        return httpx.Response(404)

    client = _make_client(handler)
    with session_context(1, "s1", "t1"):
        await get_meal_plans_and_countries(client, "backend")
    with session_context(2, "s2", "t2"):
        await get_meal_plans_and_countries(client, "backend")

    assert country_calls == 1
