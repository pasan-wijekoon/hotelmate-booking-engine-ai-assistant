import json

from backend.agents.default.coordinator.observation import Observation, classify
from backend.service.pms_client import PmsHttpError, PmsTimeout, PmsUnavailable


def test_classifies_pms_errors_for_retry_policy():
    assert classify(PmsHttpError(401))[0:2] == ("auth", False)
    assert classify(PmsHttpError(404))[0:2] == ("not_found", False)
    assert classify(PmsHttpError(503))[0:2] == ("transient", True)
    assert classify(PmsTimeout())[0:2] == ("transient", True)
    assert classify(PmsUnavailable("PMS access token is not configured"))[0:2] == ("auth", False)
    assert classify(ValueError("check_in is invalid"))[0:2] == ("validation", False)


def test_reads_legacy_and_classified_error_envelopes():
    legacy = Observation.from_result(
        "check_availability",
        {
            "success": False,
            "error": {"code": "availability_error", "message": "PMS HTTP 401 failure"},
        },
    )
    assert legacy.kind == "auth"
    assert legacy.retryable is False

    classified = Observation.from_result(
        "check_availability",
        {
            "success": False,
            "error": {
                "code": "pms_timeout",
                "message": "PMS timed out",
                "kind": "transient",
                "retryable": True,
            },
        },
    )
    assert classified.kind == "transient"
    assert classified.retryable is True


def test_model_json_is_compact_and_does_not_expose_private_fields():
    observation = Observation(
        tool="lookup",
        ok=True,
        data={
            "guest_name": "Guest Example",
            "guest_email": "guest@example.com",
            "nested": {"result": "confirmed"},
        },
    )

    rendered = observation.to_model_json()
    parsed = json.loads(rendered)
    assert " " not in rendered
    assert "Guest Example" not in rendered
    assert "guest@example.com" not in rendered
    assert parsed["data"] == {"nested": {"result": "confirmed"}}
