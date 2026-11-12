import pytest
from pydantic import ValidationError
from unittest.mock import AsyncMock, MagicMock

from backend.api import widget_config_routes
from backend.api.widget_config_routes import COLOR_KEYS, WidgetConfigPayload


def test_legacy_widget_document_receives_defaults_for_new_colors():
    config = WidgetConfigPayload.from_document({
        "theme": {"brand_color": "#123456"},
    })

    assert config.brand_color == "#123456"
    assert config.surface_color == "#ffffff"
    assert config.danger_color == "#b3261e"
    assert len(COLOR_KEYS) == 21


def test_widget_config_rejects_invalid_palette_color():
    with pytest.raises(ValidationError):
        WidgetConfigPayload(brand_color="blue")


@pytest.mark.asyncio
async def test_save_widget_config_persists_complete_palette(monkeypatch):
    collection = MagicMock()
    collection.update_one = AsyncMock()
    monkeypatch.setattr(widget_config_routes.db_manager, "db", {"chatwidget_config": collection})
    monkeypatch.setattr(
        widget_config_routes,
        "fetch_logged_user_hotels",
        AsyncMock(return_value=[{"hotelID": 12}]),
    )
    payload = WidgetConfigPayload(surface_color="#123456", send_button_hover_color="#654321")

    await widget_config_routes.save_control_panel_widget_config(12, payload, "Bearer token")

    update = collection.update_one.await_args.args[1]["$set"]["theme"]
    assert update["surface_color"] == "#123456"
    assert update["send_button_hover_color"] == "#654321"
    assert set(update) == set(COLOR_KEYS)
