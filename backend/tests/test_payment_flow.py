import pytest
from unittest.mock import AsyncMock, patch
from decimal import Decimal

from backend.service.payplus_payment_service import PayPlusPaymentService, PayPlusPaymentError
from backend.service.payment_polling_service import PaymentPollingService
from backend.coordinator.state_service import StateService
from backend.tools.default_agent_tools.common import SessionContext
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
            "pms_reservation_id": "RES-555",
            "pms_reservation_no": "RES-NO-555",
            "idempotency_key": "idemp-key-123",
            "payment_status": "none",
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
async def test_payment_polling_service_success(fake_mongo_collection):
    collection, doc = fake_mongo_collection
    state_service = StateService(db_client={"agent_states": collection})

    mock_pms = AsyncMock()
    mock_pms.get_json = AsyncMock(return_value={"status": "confirmed"})
    mock_pms.post_json = AsyncMock(return_value={"success": True})

    polling_service = PaymentPollingService(pms_client=mock_pms, state_service=state_service)

    res = await polling_service.poll_and_confirm(
        hotel_id=42,
        session_id="test-session-pay-1",
        order_id="RES-555",
        idempotency_key="idemp-key-123",
        max_duration_seconds=10,
        interval_seconds=1,
    )
    assert res["success"] is True
    assert res["status"] == "booked"
    assert doc["booking_flow"]["step"] == "booked"
    assert doc["booking_flow"]["payment_status"] == "paid"


@pytest.mark.asyncio
async def test_payment_polling_service_pms_confirmation_retry_fails(fake_mongo_collection):
    collection, doc = fake_mongo_collection
    state_service = StateService(db_client={"agent_states": collection})

    mock_pms = AsyncMock()
    mock_pms.get_json = AsyncMock(return_value={"status": "paid"})
    mock_pms.post_json = AsyncMock(side_effect=RuntimeError("PMS confirmation down"))

    polling_service = PaymentPollingService(pms_client=mock_pms, state_service=state_service)

    res = await polling_service.poll_and_confirm(
        hotel_id=42,
        session_id="test-session-pay-1",
        order_id="RES-555",
        idempotency_key="idemp-key-123",
        max_duration_seconds=10,
        interval_seconds=1,
    )
    assert res["success"] is False
    assert res["status"] == "paid_not_confirmed"
    assert doc["booking_flow"]["recovery_status"] == "paid_not_confirmed"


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
        "backend.coordinator.state_service.default_state_service._db_client",
        {"agent_states": collection},
    )
    monkeypatch.setattr(
        "backend.service.payplus_payment_service.default_payplus_service.pms",
        mock_pms,
    )

    summary = {
        "hotel_id": 42,
        "total_amount": "250.00",
        "currency_code": "USD",
        "confirmation_token": "token-123",
    }
    res = await tools["create_payment_link"].fn(
        booking_summary=summary,
        confirmation_token="token-123",
    )
    assert res["success"] is True
    assert res["data"]["payment_url"] == "https://payplus.example/checkout/session-99"
    assert res["data"]["status"] == "pending"
    assert doc["booking_flow"]["payment_status"] == "pending"
