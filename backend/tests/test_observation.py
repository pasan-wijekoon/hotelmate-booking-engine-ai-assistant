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


def test_model_json_is_compact_and_preserves_email_fields():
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
    assert "guest@example.com" in rendered
    assert parsed["data"] == {
        "guest_email": "guest@example.com",
        "nested": {"result": "confirmed"},
    }


def test_hotel_information_snippets_preserve_emails():
    observation = Observation.from_result(
        "search_hotel_information",
        {
            "success": True,
            "data": {
                "found": True,
                "message": "Guest email: guest@example.com",
                "snippets": [{
                    "text": "Contact the front desk at frontdesk@hotel.example.",
                    "source_id": "front_desk_contacts",
                }],
            },
        },
    )

    rendered = observation.to_model_json()
    assert "frontdesk@hotel.example" in rendered
    assert "guest@example.com" in rendered


def test_verified_hotel_phone_numbers_are_preserved():
    observation = Observation.from_result(
        "search_hotel_information",
        {
            "success": True,
            "data": {
                "found": True,
                "snippets": [{
                    "text": "Front desk contact: +94 77 123 4567.",
                    "source_id": "front_desk_contacts",
                }],
            },
        },
    )

    rendered = observation.to_model_json()
    assert "+94 77 123 4567" in rendered


def test_hotel_agent_email_summary_preserves_emails_for_coordinator():
    observation = Observation.from_result(
        "delegate_hotel_information",
        {
            "success": True,
            "data": {
                "agent_result": {
                    "status": "ok",
                    "summary": (
                        "The front desk email is frontdesk@hotel.example. "
                        "Your email is guest@example.com."
                    ),
                },
            },
        },
    )

    rendered = observation.to_model_json()
    assert "frontdesk@hotel.example" in rendered
    assert "guest@example.com" in rendered
