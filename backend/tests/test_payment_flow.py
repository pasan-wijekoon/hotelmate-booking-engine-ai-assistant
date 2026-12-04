import pytest
from unittest.mock import AsyncMock, patch
from decimal import Decimal
from types import SimpleNamespace

from backend.service.payplus_payment_service import PayPlusPaymentService, PayPlusPaymentError
from backend.service.payment_polling_service import PaymentPollingService
from backend.service.state_service import StateService
from backend.tools.default_agent_tools.common import SessionContext
from backend.tools.default_agent_tools.booking_agent_tools import prepare_booking_summary
from backend.tools.default_agent_tools.payment_agent_tools import build_tools


@pytest.fixture
def fake_mongo_collection():
    doc = {
        "hotel_id": 42,
        "session_id": "test-session-pay-1",
        "version": 1,
        "shared": {
            "guest_name": "Alice Smith",
            "guest_email": "alice@example.com",
            "guest_phone": "+94770000000",
        },
        "booking_flow": {
            "step": "tentative_booked",
            "pms_reservation_id": "555",
            "pms_reservation_no": "RES-NO-555",
            "idempotency_key": "idemp-key-123",
            "payment_status": "none",
            "summary_hash": None,
            "quote_amount": None,
        },
    }

    import copy
    collection = AsyncMock()
    collection.find_one = AsyncMock(side_effect=lambda q: copy.deepcopy(doc))

    async def find_one_and_update(query, update, return_document=True):
        if query.get("version") != doc.get("version"):
            return None
        doc["version"] += 1
        for k, v in update.get("$set", {}).items():
            if k.startswith("booking_flow."):
                field = k.split(".", 1)[1]
                doc["booking_flow"][field] = v
            elif k.startswith("shared."):
                field = k.split(".", 1)[1]
                doc["shared"][field] = v
            else:
                doc[k] = v
        return copy.deepcopy(doc)

    collection.find_one_and_update = AsyncMock(side_effect=find_one_and_update)
    return collection, doc


@pytest.mark.asyncio
async def test_payplus_service_get_active_ipg_and_strip_secrets():
    mock_pms = AsyncMock()
    mock_pms.get_json = AsyncMock(return_value=[
        {
            "ipgName": "PayPlus",
            "isIPGActive": True,
            "secretKey": "super-secret-key",
            "apiKey": "super-api-key",
            "SecretKey": "case-variant-secret",
            "terminalId": "TERM-123",
        },
        {
            "ipgName": "Stripe",
            "isIPGActive": False,
        }
    ])
    service = PayPlusPaymentService(pms_client=mock_pms)
    ipg = await service.get_active_payplus_ipg(42)
    assert ipg is not None
    assert ipg["ipgName"] == "PayPlus"
    assert ipg["terminalId"] == "TERM-123"
    assert "secretKey" not in ipg
    assert "apiKey" not in ipg
    assert "SecretKey" not in ipg


@pytest.mark.asyncio
async def test_payplus_service_rejects_case_variant_card_fields():
    mock_pms = AsyncMock()
    mock_pms.get_json = AsyncMock(return_value=[{"ipgName": "PayPlus", "isIPGActive": True}])
    service = PayPlusPaymentService(pms_client=mock_pms)

    with pytest.raises(ValueError, match="Payment-card data"):
        await service.create_payment_session(
            hotel_id=42,
            order_id="RES-555",
            amount="250.00",
            currency="USD",
            redirect_url="https://hotelmate.app/return",
            customer_info={"Card_Number": "4111111111111111"},
        )


@pytest.mark.asyncio
async def test_payplus_service_create_payment_session():
    mock_pms = AsyncMock()
    mock_pms.get_json = AsyncMock(return_value=[{"ipgName": "PayPlus", "isIPGActive": True}])
    mock_pms.post_json = AsyncMock(return_value={
        "result": "success",
        "data": {"link": "https://payplus.example/checkout/session-1"},
    })
    service = PayPlusPaymentService(pms_client=mock_pms)
    url = await service.create_payment_session(
        hotel_id=42,
        order_id="RES-555",
        amount="250.00",
        currency="USD",
        redirect_url="https://hotelmate.app/return",
        customer_info={"firstname": "Alice", "email": "alice@example.com"},
    )
    assert url == "https://payplus.example/checkout/session-1"
    post_payload = mock_pms.post_json.await_args.kwargs["json_data"]
    assert post_payload["hotelId"] == 42
    assert post_payload["amount"] == 250.0
    assert post_payload["customerInfo"]["firstname"] == "Alice"


@pytest.mark.asyncio
async def test_payplus_service_requires_https_checkout_url():
    mock_pms = AsyncMock()
    mock_pms.get_json = AsyncMock(return_value=[{"ipgName": "PayPlus", "isIPGActive": True}])
    mock_pms.post_json = AsyncMock(return_value={
        "result": "success",
        "data": {"link": "http://payplus.example/checkout/session-1"},
    })
    service = PayPlusPaymentService(pms_client=mock_pms)

    with pytest.raises(PayPlusPaymentError, match="valid checkout URL"):
        await service.create_payment_session(
            hotel_id=42,
            order_id="RES-555",
            amount="250.00",
            currency="USD",
            redirect_url="https://hotelmate.app/return",
        )


@pytest.mark.asyncio
async def test_payplus_service_rejects_amount_rounding_to_zero():
    mock_pms = AsyncMock()
    mock_pms.get_json = AsyncMock(return_value=[{"ipgName": "PayPlus", "isIPGActive": True}])
    service = PayPlusPaymentService(pms_client=mock_pms)

    with pytest.raises(ValueError, match="at least one cent"):
        await service.create_payment_session(
            hotel_id=42,
            order_id="RES-555",
            amount="0.004",
            currency="USD",
            redirect_url="https://hotelmate.app/return",
        )


@pytest.mark.asyncio
async def test_payment_polling_service_success(fake_mongo_collection, monkeypatch):
    collection, doc = fake_mongo_collection
    state_service = StateService(db_client={"agent_states": collection})
    confirm_reservation = AsyncMock(return_value={"success": True})
    monkeypatch.setattr(
        "backend.service.payment_polling_service.default_pms_client.update_reservation_status",
        confirm_reservation,
    )

    polling_service = PaymentPollingService(
        state_service=state_service,
        status_reader=AsyncMock(return_value={"paymentStatus": "paid"}),
    )

    res = await polling_service.poll_and_confirm(
        hotel_id=42,
        session_id="test-session-pay-1",
        order_id="RES-555",
        max_duration_seconds=1,
        interval_seconds=0,
    )
    assert res["success"] is True
    assert res["status"] == "booked"
    assert doc["booking_flow"]["payment_status"] == "paid"
    assert doc["booking_flow"]["step"] == "booked"
    assert doc["booking_flow"]["recovery_status"] == "resolved"
    confirm_reservation.assert_awaited_once_with(555, "confirmed")


@pytest.mark.asyncio
async def test_payment_is_not_marked_booked_when_pms_confirmation_fails(
    fake_mongo_collection,
    monkeypatch,
):
    collection, doc = fake_mongo_collection
    state_service = StateService(db_client={"agent_states": collection})
    monkeypatch.setattr(
        "backend.service.payment_polling_service.default_pms_client.update_reservation_status",
        AsyncMock(side_effect=RuntimeError("PMS unavailable")),
    )
    polling_service = PaymentPollingService(
        state_service=state_service,
        status_reader=AsyncMock(return_value={"paymentStatus": "paid"}),
    )

    result = await polling_service.poll_and_confirm(
        hotel_id=42,
        session_id="test-session-pay-1",
        order_id="RES-555",
        max_duration_seconds=1,
        interval_seconds=0,
    )

    assert result == {"success": False, "status": "paid_not_confirmed"}
    assert doc["booking_flow"]["payment_status"] == "paid"
    assert doc["booking_flow"]["step"] == "tentative_booked"
    assert doc["booking_flow"]["recovery_status"] == "paid_not_confirmed"


@pytest.mark.asyncio
async def test_payment_polling_service_does_not_call_unverified_contract(fake_mongo_collection):
    collection, doc = fake_mongo_collection
    state_service = StateService(db_client={"agent_states": collection})
    polling_service = PaymentPollingService(state_service=state_service)

    res = await polling_service.poll_and_confirm(
        hotel_id=42,
        session_id="test-session-pay-1",
        order_id="RES-555",
        max_duration_seconds=1,
        interval_seconds=0,
    )
    assert res["success"] is False
    assert res["status"] == "status_unavailable"
    assert doc["booking_flow"]["payment_status"] == "none"


@pytest.mark.asyncio
async def test_payment_job_collection_supports_mongo_database_objects():
    collection = object()

    class MongoDatabase:
        def __getitem__(self, name):
            assert name == "payment_jobs"
            return collection

    polling_service = PaymentPollingService(
        state_service=SimpleNamespace(_db_client=MongoDatabase())
    )

    assert await polling_service._job_collection() is collection


@pytest.mark.asyncio
async def test_context_bound_payment_link_tool(fake_mongo_collection, monkeypatch):
    collection, doc = fake_mongo_collection
    mock_pms = AsyncMock()
    mock_pms.get_json = AsyncMock(return_value=[{"ipgName": "PayPlus", "isIPGActive": True}])
    mock_pms.post_json = AsyncMock(return_value={
        "result": "success",
        "data": {"link": "https://payplus.example/checkout/session-99"},
    })

    ctx = SessionContext(hotel_id=42, session_id="test-session-pay-1", pms=mock_pms)
    tools = {t.name: t for t in build_tools(ctx)}

    monkeypatch.setattr(
        "backend.service.state_service.default_state_service._db_client",
        {"agent_states": collection},
    )
    monkeypatch.setattr(
        "backend.service.payplus_payment_service.default_payplus_service.pms",
        mock_pms,
    )

    summary_result = prepare_booking_summary(
        hotel_id=42,
        room_type_id=7,
        rate_plan_id=9,
        check_in="2027-01-01",
        check_out="2027-01-03",
        adults=2,
        total_amount="250.00",
        currency_code="USD",
    )
    summary = summary_result["summary"]
    doc["booking_flow"]["summary_hash"] = summary["confirmation_token"]
    doc["booking_flow"]["summary"] = summary
    doc["booking_flow"]["quote_amount"] = Decimal("250.00")
    doc["booking_flow"]["currency_code"] = "USD"
    doc["booking_flow"]["step"] = "tentative_booked"
    doc["booking_flow"]["pms_reservation_no"] = "RES-PAY-1"
    res = await tools["create_payment_link"].fn(order_id="RES-PAY-1")
    assert res["success"] is True
    assert res["data"]["payment_url"] == "https://payplus.example/checkout/session-99"
    assert res["data"]["status"] == "pending"
    assert res["data"]["tracking_status"] == "unavailable"
    assert doc["booking_flow"]["payment_status"] == "pending"
