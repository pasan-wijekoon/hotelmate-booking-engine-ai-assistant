import pytest

from backend.core.context import (
    get_session_context,
    normalize_hotel_id,
    session_context,
)


def test_normalize_hotel_id_accepts_int_and_numeric_string():
    assert normalize_hotel_id(42) == 42
    assert normalize_hotel_id("42") == 42


@pytest.mark.parametrize("value", [True, "", "12.5", 2**63])
def test_normalize_hotel_id_rejects_invalid_values(value):
    with pytest.raises((TypeError, ValueError)):
        normalize_hotel_id(value)


def test_session_context_is_isolated():
    with session_context(hotel_id=1, session_id="session-a", trace_id="trace-a"):
        assert get_session_context().hotel_id == 1
        assert get_session_context().session_id == "session-a"
        with session_context(hotel_id=2, session_id="session-b", trace_id="trace-b"):
            assert get_session_context().hotel_id == 2
        assert get_session_context().session_id == "session-a"
