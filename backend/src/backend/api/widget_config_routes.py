from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Path
from pydantic import BaseModel, Field

from backend.api.control_panel_hotel_routes import fetch_logged_user_hotels
from backend.db.database import db_manager
from backend.models.chatwidget_config import RecommendationChip

router = APIRouter(prefix="/api/widget-config", tags=["Widget Configuration"])

DEFAULT_CHIPS = [
    "Check room availability",
    "Cancellation policy",
    "Check-in and check-out times",
]

DEFAULT_GREETING = (
    "Hi, I can help with room availability, rates, bookings and hotel policies. "
    "What do you need?"
)

COLOR_KEYS = (
    "brand_color",
    "text_color",
    "muted_text_color",
    "soft_surface_color",
    "border_color",
    "link_color",
    "surface_color",
    "input_border_color",
    "placeholder_color",
    "hover_surface_color",
    "selected_surface_color",
    "selected_border_color",
    "scrollbar_color",
    "scrollbar_hover_color",
    "scrollbar_active_color",
    "danger_color",
    "danger_surface_color",
    "send_button_text_color",
    "send_button_hover_color",
    "shadow_color",
    "overlay_color",
)


class WidgetConfigPayload(BaseModel):
    
    hotel_name: str = Field(default="", max_length=120)
    logo_url: str | None = Field(default=None, max_length=2048)
    brand_color: str = Field(default="#00aeef", pattern=r"^#[0-9a-fA-F]{6}$")
    text_color: str = Field(default="#0d2b3b", pattern=r"^#[0-9a-fA-F]{6}$")
    muted_text_color: str = Field(default="#566b78", pattern=r"^#[0-9a-fA-F]{6}$")
    soft_surface_color: str = Field(default="#eef3f6", pattern=r"^#[0-9a-fA-F]{6}$")
    border_color: str = Field(default="#d8e2e8", pattern=r"^#[0-9a-fA-F]{6}$")
    link_color: str = Field(default="#00709f", pattern=r"^#[0-9a-fA-F]{6}$")
    surface_color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    input_border_color: str = Field(default="#b9c8d2", pattern=r"^#[0-9a-fA-F]{6}$")
    placeholder_color: str = Field(default="#74868f", pattern=r"^#[0-9a-fA-F]{6}$")
    hover_surface_color: str = Field(default="#e6f7fe", pattern=r"^#[0-9a-fA-F]{6}$")
    selected_surface_color: str = Field(default="#eaf8fe", pattern=r"^#[0-9a-fA-F]{6}$")
    selected_border_color: str = Field(default="#bfe9fa", pattern=r"^#[0-9a-fA-F]{6}$")
    scrollbar_color: str = Field(default="#b7c7d1", pattern=r"^#[0-9a-fA-F]{6}$")
    scrollbar_hover_color: str = Field(default="#93aab8", pattern=r"^#[0-9a-fA-F]{6}$")
    scrollbar_active_color: str = Field(default="#6f8a99", pattern=r"^#[0-9a-fA-F]{6}$")
    danger_color: str = Field(default="#b3261e", pattern=r"^#[0-9a-fA-F]{6}$")
    danger_surface_color: str = Field(default="#fdf2f2", pattern=r"^#[0-9a-fA-F]{6}$")
    send_button_text_color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    send_button_hover_color: str = Field(default="#008ec3", pattern=r"^#[0-9a-fA-F]{6}$")
    shadow_color: str = Field(default="#0d2b3b", pattern=r"^#[0-9a-fA-F]{6}$")
    overlay_color: str = Field(default="#0d2b3b", pattern=r"^#[0-9a-fA-F]{6}$")
    greeting: str = Field(default=DEFAULT_GREETING, max_length=300)
    chips: list[str] = Field(default_factory=lambda: DEFAULT_CHIPS.copy(), max_length=20)

    @classmethod
    def from_document(cls, document: dict | None) -> "WidgetConfigPayload":
        if not document:
            return cls()
        theme = document.get("theme") or {}
        chips = document.get("chips") or []
        return cls(
            hotel_name=document.get("hotel_name", ""),
            logo_url=document.get("logo_url"),
            **{key: theme.get(key, getattr(cls(), key)) for key in COLOR_KEYS},
            greeting=document.get("greeting", DEFAULT_GREETING),
            chips=[
                chip["chip_text"] if isinstance(chip, dict) else chip
                for chip in chips
                if isinstance(chip, str)
                or isinstance(chip, dict) and chip.get("is_active", True)
            ],
        )


def _get_db():
    if db_manager.db is None:
        raise HTTPException(status_code=503, detail="Database connection is not available.")
    return db_manager.db


async def _load_config(hotel_id: int) -> WidgetConfigPayload:
    document = await _get_db()["chatwidget_config"].find_one({"hotel_id": hotel_id})
    return WidgetConfigPayload.from_document(document)


async def _require_hotel_access(hotel_id: int, authorization: str | None) -> None:
    hotels = await fetch_logged_user_hotels(authorization)
    if not any(hotel.get("hotelID") == hotel_id for hotel in hotels):
        raise HTTPException(status_code=403, detail="You do not have access to this hotel.")


@router.get("/public/{hotel_id}")
async def get_public_widget_config(
    hotel_id: Annotated[int, Path(gt=0)],
) -> dict[str, object]:
    return (await _load_config(hotel_id)).model_dump()


@router.get("/{hotel_id}")
async def get_control_panel_widget_config(
    hotel_id: Annotated[int, Path(gt=0)],
    authorization: str | None = Header(default=None),
) -> dict[str, object]:
    await _require_hotel_access(hotel_id, authorization)
    return (await _load_config(hotel_id)).model_dump()


@router.put("/{hotel_id}")
async def save_control_panel_widget_config(
    hotel_id: Annotated[int, Path(gt=0)],
    payload: WidgetConfigPayload,
    authorization: str | None = Header(default=None),
) -> dict[str, object]:
    await _require_hotel_access(hotel_id, authorization)
    config = payload.model_dump()
    await _get_db()["chatwidget_config"].update_one(
        {"hotel_id": hotel_id},
        {
            "$set": {
                "hotel_name": config["hotel_name"],
                "logo_url": config["logo_url"],
                "theme": {key: config[key] for key in COLOR_KEYS},
                "greeting": config["greeting"],
                "chips": [
                    RecommendationChip(chip_text=chip, sort_order=index).model_dump()
                    for index, chip in enumerate(config["chips"])
                ],
            },
            "$setOnInsert": {"hotel_id": hotel_id},
        },
        upsert=True,
    )
    return config
