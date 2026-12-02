from unittest.mock import AsyncMock, MagicMock
import pytest
import httpx

from backend.service.pms_client import (
    PmsClient,
    PmsUnavailable,
    PmsTimeout,
    PmsHttpError,
    PmsBadPayload,
)
from backend.service.state_service import (
    StateService,
    StateConflictError,
    FieldOwnershipError,
)
from backend.tools.default_agent_tools.common import (
    validate_description,
    validate_positive_int,
    parse_iso_date,
    validate_stay_dates,
    success_envelope,
    error_envelope,
)


def test_tool_description_validation():
    valid = "Checks availability. Inputs: check_in (str). Output: available (bool)."
    validate_description(valid, "test_tool")

    with pytest.raises(ValueError, match="missing 'Inputs:'"):
        validate_description("Checks availability. Output: ok.", "bad_tool")

    with pytest.raises(ValueError, match="missing 'Output:'"):
        validate_description("Checks availability. Inputs: x.", "bad_tool")


def test_validators():
    assert validate_positive_int(10, "count") == 10
    with pytest.raises(ValueError):
        validate_positive_int(-1, "count")
    with pytest.raises(ValueError):
        validate_positive_int("10", "count")
    with pytest.raises(ValueError):
        validate_positive_int(True, "count")

    cin, cout = validate_stay_dates("2026-12-01", "2026-12-05")
    assert cin.isoformat() == "2026-12-01"
    assert cout.isoformat() == "2026-12-05"

    with pytest.raises(ValueError, match="must be after"):
        validate_stay_dates("2026-12-05", "2026-12-01")

    assert parse_iso_date("2026-12-4", "check_in").isoformat() == "2026-12-04"
    assert parse_iso_date("2026/12/4", "check_in").isoformat() == "2026-12-04"
    with pytest.raises(ValueError, match="year-first"):
        parse_iso_date("12/4/2026", "check_in")


def test_envelopes():
    s = success_envelope(data={"rooms": [1, 2]})
    assert s["success"] is True
    assert s["error"] is None
    assert len(s["data"]["rooms"]) == 2

    e = error_envelope("bad_input", "Invalid room id")
    assert e["success"] is False
    assert e["error"]["code"] == "bad_input"


@pytest.mark.asyncio
async def test_pms_client_success():
    captured_headers = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.update(request.headers)
        return httpx.Response(200, json=[{"hotelRoomTypeID": 1, "roomType": "Deluxe"}])

    transport = httpx.MockTransport(handler)
    client = PmsClient(base_url="https://api.test", access_token="token", transport=transport)
    data = await client.get_json("/api/hotelroomtype/hotel/1")
    assert len(data) == 1
    assert data[0]["roomType"] == "Deluxe"
    assert captured_headers["authorization"] == "Bearer token"


@pytest.mark.asyncio
async def test_rate_plan_availability_accepts_swagger_object_and_sends_datetime_dates():
    captured_params = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if "/availability/" in request.url.path:
            captured_params.update(request.url.params)
            return httpx.Response(
                200,
                json={
                    "hotelRatePlanID": 11,
                    "rateDate": "2026-12-08",
                    "roomTypeID": 7,
                    "defaultRate": 150.0,
                },
            )
        return httpx.Response(
            200,
            json={"hotelRatePlanID": 11, "title": "IBE Resident", "mealPlanID": 2},
        )

    client = PmsClient(
        base_url="https://api.test",
        access_token="token",
        transport=httpx.MockTransport(handler),
    )

    rows = await client.get_hotel_rateplans_availability(
        42, "2026-12-08", "2026-12-10"
    )

    assert captured_params["startDate"] == "2026-12-08T00:00:00"
    assert captured_params["endDate"] == "2026-12-10T00:00:00"
    assert rows == [{
        "hotelRatePlanID": 11,
        "rateDate": "2026-12-08",
        "roomTypeID": 7,
        "defaultRate": 150.0,
        "title": "IBE Resident",
        "ratePlanName": "IBE Resident",
        "mealPlanId": 2,
    }]


@pytest.mark.asyncio
async def test_pms_client_errors():
    def error_handler(request: httpx.Request) -> httpx.Response:
        if "timeout" in str(request.url):
            raise httpx.ReadTimeout("Timeout")
        if "bad_json" in str(request.url):
            return httpx.Response(200, text="not json")
        return httpx.Response(404, text="Not Found")

    transport = httpx.MockTransport(error_handler)
    client = PmsClient(base_url="https://api.test", access_token="token", transport=transport)

    with pytest.raises(PmsTimeout):
        await client.get_json("/timeout")

    with pytest.raises(PmsBadPayload):
        await client.get_json("/bad_json")

    with pytest.raises(PmsHttpError) as exc_info:
        await client.get_json("/not_found")
    assert exc_info.value.status_code == 404
    assert exc_info.value.code == "not_found"
    assert "Not Found" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_pms_http_error_retains_response_detail_for_logs_only():
    detail = '{"type":"validation","title":"currencyCode is required"}'

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text=detail)

    client = PmsClient(
        base_url="https://api.test",
        access_token="token",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PmsHttpError) as exc_info:
        await client.get_json("/api/hotelrateplans/calculate-rate")

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == detail
    assert "currencyCode" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_pms_wrapped_lists_are_accepted_but_malformed_shapes_are_bad_payload():
    def handler(request: httpx.Request) -> httpx.Response:
        if "available-rooms" in str(request.url):
            if request.url.params.get("hotelRoomTypeId") == "7":
                return httpx.Response(200, json={"items": [{"hotelRoomTypeID": 7}]})
            return httpx.Response(200, json={"unexpected": []})
        if "/api/mealplan" in str(request.url):
            return httpx.Response(200, json={"data": [{"mealPlanID": 1}]})
        return httpx.Response(200, json={"data": [{"mealPlanID": 1}]})

    client = PmsClient(
        base_url="https://api.test",
        access_token="token",
        transport=httpx.MockTransport(handler),
    )

    rooms = await client.get_available_rooms(42, 7, "2026-12-04", "2026-12-06")
    assert rooms == [{"hotelRoomTypeID": 7}]

    with pytest.raises(PmsBadPayload):
        await client.get_available_rooms(42, 8, "2026-12-04", "2026-12-06")

    meals = await client.get_meal_plans()
    assert meals == [{"mealPlanID": 1}]


@pytest.mark.asyncio
async def test_state_service_ownership_and_conflict():
    mock_collection = MagicMock()
    mock_db = {"agent_states": mock_collection}
    state_svc = StateService(db_client=mock_db)

    # Ownership check failure: upselling trying to write check_in
    with pytest.raises(FieldOwnershipError):
        await state_svc.update_shared_state(
            hotel_id=1,
            session_id="s1",
            expected_version=1,
            updates={"check_in": "2026-12-01"},
            writer_name="upselling",
        )

    # Optimistic locking conflict
    mock_collection.find_one_and_update = AsyncMock(return_value=None)
    with pytest.raises(StateConflictError):
        await state_svc.update_shared_state(
            hotel_id=1,
            session_id="s1",
            expected_version=1,
            updates={"selected_package_ids": [10]},
            writer_name="upselling",
        )


@pytest.mark.asyncio
async def test_state_update_does_not_clear_selection_when_stay_is_unchanged():
    existing = {
        "hotel_id": 1,
        "session_id": "s1",
        "version": 2,
        "shared": {
            "check_in": "2026-12-04T00:00:00+00:00",
            "check_out": "2026-12-06T00:00:00+00:00",
            "adults": 2,
            "children": 1,
            "room_type_id": 7,
            "room_type": "Deluxe",
        },
    }
    collection = MagicMock()
    collection.find_one = AsyncMock(return_value=dict(existing))

    async def find_one_and_update(query, update, return_document=True):
        set_fields = update["$set"]
        assert set_fields["shared.room_type_id"] == 7
        assert "shared.room_type" not in set_fields
        return dict(existing)

    collection.find_one_and_update = AsyncMock(side_effect=find_one_and_update)
    service = StateService(db_client={"agent_states": collection})

    await service.update_shared_state(
        hotel_id=1,
        session_id="s1",
        expected_version=2,
        updates={
            "check_in": "2026-12-04",
            "check_out": "2026-12-06",
            "adults": 2,
            "children": 1,
            "room_type_id": 7,
        },
        writer_name="availability_check",
    )


@pytest.mark.asyncio
async def test_state_service_get_state_and_retry_shared_update():
    state_doc = {
        "hotel_id": 1,
        "session_id": "s1",
        "version": 1,
        "shared": {},
        "booking_flow": {},
    }
    collection = MagicMock()
    collection.find_one = AsyncMock(side_effect=lambda query: dict(state_doc))
    calls = 0

    async def find_one_and_update(query, update, return_document=True):
        nonlocal calls
        calls += 1
        if calls == 1:
            state_doc["version"] += 1
            return None
        state_doc["version"] += 1
        state_doc["shared"].update({
            key.removeprefix("shared."): value
            for key, value in update["$set"].items()
            if key.startswith("shared.")
        })
        return dict(state_doc)

    collection.find_one_and_update = AsyncMock(side_effect=find_one_and_update)
    state_svc = StateService(db_client={"agent_states": collection})

    parsed = await state_svc.get_state("s1", hotel_id=1)
    assert parsed is not None
    assert parsed.session_id == "s1"

    result = await state_svc.apply_shared_updates(
        hotel_id=1,
        session_id="s1",
        updates={"adults": 2},
        writer_name="availability_check",
    )
    assert result["version"] == 3
    assert result["shared"]["adults"] == 2
    assert collection.find_one_and_update.await_count == 2


@pytest.mark.asyncio
async def test_state_service_logs_and_surfaces_ownership_error(caplog):
    collection = MagicMock()
    collection.find_one = AsyncMock(return_value={
        "hotel_id": 1,
        "session_id": "s1",
        "version": 1,
    })
    state_svc = StateService(db_client={"agent_states": collection})

    with pytest.raises(FieldOwnershipError):
        await state_svc.apply_shared_updates(
            hotel_id=1,
            session_id="s1",
            updates={"check_in": "2026-12-01"},
            writer_name="upselling",
        )
    assert "ownership violation" in caplog.text


@pytest.mark.asyncio
async def test_state_service_caps_compact_trace_entries():
    state_doc = {
        "hotel_id": 1,
        "session_id": "s1",
        "version": 1,
        "trace": [],
    }
    collection = MagicMock()
    collection.find_one = AsyncMock(return_value=state_doc)

    async def find_one_and_update(query, update, return_document=True):
        state_doc["trace"].extend(update["$push"]["trace"]["$each"])
        state_doc["trace"] = state_doc["trace"][update["$push"]["trace"]["$slice"]:]
        state_doc["version"] += 1
        return state_doc

    collection.find_one_and_update = AsyncMock(side_effect=find_one_and_update)
    state_svc = StateService(db_client={"agent_states": collection})
    entries = [
        {
            "ts": f"2026-12-01T00:00:{index:02d}+00:00",
            "tool": "check_availability",
            "ok": True,
            "kind": "ok",
            "summary": f"Observation {index}",
        }
        for index in range(25)
    ]

    await state_svc.append_trace_entries(1, "s1", entries)

    assert len(state_doc["trace"]) == 20
    assert state_doc["trace"][0]["summary"] == "Observation 5"
    assert state_doc["trace"][-1]["summary"] == "Observation 24"
