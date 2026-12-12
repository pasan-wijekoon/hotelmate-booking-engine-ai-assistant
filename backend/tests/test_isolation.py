from pathlib import Path

from backend.core.context import SessionContext
from backend.data.index_guard import scan_for_raw_collection_access
from backend.data.repository import _assert_hotel_document


class HotelShape:
    hotel_id = 2


def test_raw_collection_access_guard():
    violations = scan_for_raw_collection_access(
        str(Path(__file__).resolve().parents[1] / "src")
    )
    assert violations == [], violations


def test_session_context_is_tenant_specific():
    context_a = SessionContext(hotel_id=1, session_id="a", trace_id="trace-a")
    context_b = SessionContext(hotel_id=2, session_id="b", trace_id="trace-b")
    assert context_a.hotel_id != context_b.hotel_id


def test_wrong_hotel_document_is_rejected():
    document = HotelShape()
    try:
        _assert_hotel_document(document, 1)
    except RuntimeError as exc:
        assert "outside active hotel context" in str(exc)
    else:
        raise AssertionError("wrong-hotel document was accepted")
