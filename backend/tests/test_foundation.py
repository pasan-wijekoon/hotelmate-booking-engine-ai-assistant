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
from backend.coordinator.state_service import (
    StateService,
    StateConflictError,
    FieldOwnershipError,
)
from backend.tools.default_agent_tools.common import (
    validate_description,
    validate_positive_int,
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
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[{"hotelRoomTypeID": 1, "roomType": "Deluxe"}])

    transport = httpx.MockTransport(handler)
    client = PmsClient(base_url="https://api.test", access_token="token", transport=transport)
    data = await client.get_json("/api/hotelroomtype/hotel/1")
    assert len(data) == 1
    assert data[0]["roomType"] == "Deluxe"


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
