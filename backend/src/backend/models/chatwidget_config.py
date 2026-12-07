from typing import Optional
from pydantic import BaseModel, Field
from backend.models.common import MongoBaseModel, PyObjectId


class WidgetTheme(BaseModel):
    brand_color: str = Field(default="#00aeef", description="Brand color, CSS --brand")
    text_color: str = Field(default="#0d2b3b", description="Text color, CSS --ink")
    muted_text_color: str = Field(default="#566b78", description="Muted text color, CSS --muted")
    soft_surface_color: str = Field(default="#eef3f6", description="Soft surface color, CSS --mist")
    border_color: str = Field(default="#d8e2e8", description="Border color, CSS --line")
    link_color: str = Field(default="#00709f", description="Link color, CSS --link")
    surface_color: str = Field(default="#ffffff")
    input_border_color: str = Field(default="#b9c8d2")
    placeholder_color: str = Field(default="#74868f")
    hover_surface_color: str = Field(default="#e6f7fe")
    selected_surface_color: str = Field(default="#eaf8fe")
    selected_border_color: str = Field(default="#bfe9fa")
    scrollbar_color: str = Field(default="#b7c7d1")
    scrollbar_hover_color: str = Field(default="#93aab8")
    scrollbar_active_color: str = Field(default="#6f8a99")
    danger_color: str = Field(default="#b3261e")
    danger_surface_color: str = Field(default="#fdf2f2")
    send_button_text_color: str = Field(default="#ffffff")
    send_button_hover_color: str = Field(default="#008ec3")
    shadow_color: str = Field(default="#0d2b3b")
    overlay_color: str = Field(default="#0d2b3b")


class RecommendationChip(BaseModel):
    chip_text: str = Field(..., min_length=1, description="Text shown on the chip")
    sort_order: int = Field(..., ge=0, description="Chips are shown in this order")
    is_active: bool = Field(default=True, description="Whether the chip is active")


class ChatWidgetConfig(MongoBaseModel):
    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    hotel_id: Optional[int] = Field(
        default=None,
        description="Hotel ID. Null marks the platform default document",
    )
    hotel_name: str = Field(default="", max_length=120)
    widget_position: str = Field(default="right", pattern=r"^(left|right)$")
    launcher_style: str = Field(default="icon", pattern=r"^(icon|icon_text)$")
    logo_url: Optional[str] = Field(default=None, description="URL of the hotel logo")
    theme: WidgetTheme = Field(default_factory=WidgetTheme)
    greeting: str = Field(
        default="Hi, I can help with room availability, rates, bookings and hotel policies. What do you need?",
        max_length=300,
    )
    chips: list[RecommendationChip] = Field(default_factory=list)


class ChatWidgetConfigCreate(BaseModel):
    hotel_id: Optional[int] = None
    logo_url: Optional[str] = None
    widget_position: str = Field(default="right", pattern=r"^(left|right)$")
    launcher_style: str = Field(default="icon", pattern=r"^(icon|icon_text)$")
    theme: Optional[WidgetTheme] = Field(default_factory=WidgetTheme)
    chips: Optional[list[RecommendationChip]] = Field(default_factory=list)


class ChatWidgetConfigUpdate(BaseModel):
    logo_url: Optional[str] = None
    widget_position: str = Field(default="right", pattern=r"^(left|right)$")
    launcher_style: str = Field(default="icon", pattern=r"^(icon|icon_text)$")
    theme: Optional[WidgetTheme] = None
    chips: Optional[list[RecommendationChip]] = None


class ChatWidgetConfigResponse(ChatWidgetConfig):
    pass
