import pytest
from unittest.mock import AsyncMock, patch

from backend.service.state_service import (
    StateMachineError,
    StateService,
    default_state_service,
    FieldOwnershipError,
)
from backend.tools.default_agent_tools.common import SessionContext
from backend.tools.default_agent_tools.booking_agent_tools import (
    build_tools,
    prepare_booking_summary,
)


@pytest.fixture
def fake_mongo_collection():
    collection = AsyncMock()
    doc = {
        "hotel_id": 42,
        "session_id": "test-session-123",
        "version": 1,
        "shared": {
            "guest_name": "Jane Doe",
            "guest_email": "jane@example.com",
            "guest_phone": "+94771234567",
            "country": "LK",
            "availability_suggestion_round": 2,
        },
        "booking_flow": {
            "step": "summary_shown",
            "summary_hash": None,
        },
    }

    import copy
    async def find_one(query):
        return copy.deepcopy(doc)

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

    collection.find_one = AsyncMock(side_effect=find_one)
    collection.find_one_and_update = AsyncMock(side_effect=find_one_and_update)
    collection.insert_one = AsyncMock()
    return collection


@pytest.mark.asyncio
async def test_booking_state_machine_progression(fake_mongo_collection):
    state_service = StateService(db_client={"agent_states": fake_mongo_collection})
    
    # 1. Update booking flow to summary_shown
    updated = await state_service.update_booking_flow(
        hotel_id=42,
        session_id="test-session-123",
        expected_version=1,
        updates={"step": "summary_shown", "summary_hash": "token-xyz"},
        writer_name="booking",
    )
    assert updated["booking_flow"]["step"] == "summary_shown"
    assert updated["booking_flow"]["summary_hash"] == "token-xyz"
    assert updated["version"] == 2

    # 2. Update booking flow to confirmed
    updated = await state_service.update_booking_flow(
        hotel_id=42,
        session_id="test-session-123",
        expected_version=2,
        updates={"step": "confirmed"},
        writer_name="booking",
    )
    assert updated["booking_flow"]["step"] == "confirmed"
    assert updated["version"] == 3

    # 3. Update booking flow to rechecked
    updated = await state_service.update_booking_flow(
        hotel_id=42,
        session_id="test-session-123",
        expected_version=3,
        updates={"step": "rechecked"},
        writer_name="booking",
    )
    assert updated["booking_flow"]["step"] == "rechecked"
    assert updated["version"] == 4

    # 4. Update booking flow to booked
    idempotency_key = StateService.calculate_idempotency_key(42, "test-session-123", "token-xyz")
    updated = await state_service.update_booking_flow(
        hotel_id=42,
        session_id="test-session-123",
        expected_version=4,
        updates={
            "step": "booked",
            "idempotency_key": idempotency_key,
            "pms_reservation_id": "RES-999",
        },
        writer_name="booking",
    )
    assert updated["booking_flow"]["step"] == "booked"
    assert updated["booking_flow"]["idempotency_key"] == idempotency_key
    assert updated["booking_flow"]["pms_reservation_id"] == "RES-999"


@pytest.mark.asyncio
async def test_booking_state_rejects_recheck_before_confirmation(fake_mongo_collection):
    state_service = StateService(db_client={"agent_states": fake_mongo_collection})

    with pytest.raises(StateMachineError) as exc:
        await state_service.update_booking_flow(
            hotel_id=42,
            session_id="test-session-123",
            expected_version=1,
            updates={"step": "rechecked"},
            writer_name="booking",
        )

    assert "summary_shown" in str(exc.value)


@pytest.mark.asyncio
async def test_stay_change_does_not_reset_suggestion_round_count(fake_mongo_collection):
    collection = fake_mongo_collection
    state_service = StateService(db_client={"agent_states": collection})

    updated = await state_service.update_shared_state(
        hotel_id=42,
        session_id="test-session-123",
        expected_version=1,
        updates={"check_in": "2026-12-01"},
        writer_name="availability_check",
    )

    assert updated["shared"]["availability_suggestion_round"] == 2


@pytest.mark.asyncio
async def test_availability_change_clears_stale_offers(fake_mongo_collection):
    collection = fake_mongo_collection
    state_service = StateService(db_client={"agent_states": collection})

    await state_service.update_shared_state(
        hotel_id=42,
        session_id="test-session-123",
        expected_version=1,
        updates={
            "offered_rate_plan_ids": [170],
            "offered_meal_plan_ids": [1],
        },
        writer_name="system",
    )

    updated = await state_service.update_shared_state(
        hotel_id=42,
        session_id="test-session-123",
        expected_version=2,
        updates={"room_type_id": 6},
        writer_name="availability_check",
    )

    assert updated["shared"]["room_type_id"] == 6
    assert updated["shared"]["offered_rate_plan_ids"] == []
    assert updated["shared"]["offered_meal_plan_ids"] == []


@pytest.mark.asyncio
async def test_booking_flow_forbidden_writer(fake_mongo_collection):
    state_service = StateService(db_client={"agent_states": fake_mongo_collection})
    with pytest.raises(FieldOwnershipError):
        await state_service.update_booking_flow(
            hotel_id=42,
            session_id="test-session-123",
            expected_version=1,
            updates={"step": "booked"},
            writer_name="rate_plan_selection",
        )


@pytest.mark.asyncio
async def test_context_bound_booking_flow_execution(fake_mongo_collection, monkeypatch):
    mock_pms = AsyncMock()
    mock_pms.post_json = AsyncMock(return_value={"id": "RES-888", "status": "confirmed"})
    
    ctx = SessionContext(hotel_id=42, session_id="test-session-123", pms=mock_pms)
    tools = {t.name: t for t in build_tools(ctx)}

    monkeypatch.setattr(
        "backend.service.state_service.default_state_service._db_client",
        {"agent_states": fake_mongo_collection},
    )
    monkeypatch.setattr(
        "backend.tools.default_agent_tools.booking_agent_tools.calculate_hotel_rate",
        AsyncMock(return_value={
            "success": True,
            "calculation": {
                "total_rate": "300.00",
                "currency_code": "USD",
            },
        }),
    )

    # Prepare summary
    prep_res = await tools["prepare_booking_summary"].fn(
        room_type_id=1,
        rate_plan_id=2,
        check_in="2026-12-01",
        check_out="2026-12-03",
        adults=2,
    )
    assert prep_res["success"] is True
    token = prep_res["data"]["confirmation_token"]

    # Confirm summary
    confirm_res = await tools["confirm_booking_summary"].fn()
    assert confirm_res["success"] is True, f"Failed: {confirm_res}"
    assert confirm_res["data"]["confirmed"] is True

    # Recheck
    recheck_mock = AsyncMock(return_value={
            "success": True,
            "available": True,
            "total_amount": "300.00",
            "currency_code": "USD",
            "rate_changed": False,
        })
    with patch(
        "backend.tools.default_agent_tools.booking_agent_tools.recheck_booking",
        recheck_mock,
    ):
        mismatched_recheck = await tools["recheck_booking"].fn(
            room_type_id=99,
            rate_plan_id=2,
            check_in="2026-12-01",
            check_out="2026-12-03",
            adults=2,
            children=0,
        )
        assert mismatched_recheck["success"] is False
        assert mismatched_recheck["error"]["code"] == "booking_selection_mismatch"
        recheck_mock.assert_not_awaited()

        recheck_mock.return_value["currency_code"] = "EUR"
        currency_changed = await tools["recheck_booking"].fn(
            room_type_id=1,
            rate_plan_id=2,
            check_in="2026-12-01",
            check_out="2026-12-03",
            adults=2,
            children=0,
        )
        assert currency_changed["data"]["rate_changed"] is True
        create_before_confirming_new_rate = await tools["create_booking"].fn()
        assert create_before_confirming_new_rate["success"] is False
        assert create_before_confirming_new_rate["error"]["code"] == "booking_not_rechecked"

        recheck_mock.return_value["currency_code"] = "USD"
        recheck_res = await tools["recheck_booking"].fn(
            room_type_id=1,
            rate_plan_id=2,
            check_in="2026-12-01",
            check_out="2026-12-03",
            adults=2,
        )
        assert recheck_res["success"] is True, recheck_res

    # Create final booking
    booking_res = await tools["create_booking"].fn()
    assert booking_res["success"] is True
    assert booking_res["data"]["status"] == "tentative"
    assert booking_res["data"]["reservation_id"] == "RES-888"
    assert "idempotency_key" in booking_res["data"]
    assert mock_pms.post_json.await_args.kwargs["json_data"]["data"][0]["attributes"]["status"] == "tentative"
