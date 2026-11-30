from pathlib import Path

from backend.config import (
    BASE_DIR,
    HOTEL_INFORMATION_VECTOR_DIR,
    _resolve_configured_path,
)


def test_relative_configured_path_is_resolved_from_backend_root():
    relative_path = Path("data") / "hotel_information_vectors"

    resolved = _resolve_configured_path(str(relative_path), BASE_DIR / "fallback")

    assert resolved == BASE_DIR / relative_path
    assert resolved.is_absolute()


def test_absolute_configured_path_is_preserved():
    absolute_path = BASE_DIR / "custom-vector-store"
    resolved = _resolve_configured_path(str(absolute_path), BASE_DIR / "fallback")

    assert resolved == absolute_path


def test_hotel_information_vector_path_is_absolute():
    assert HOTEL_INFORMATION_VECTOR_DIR.is_absolute()
