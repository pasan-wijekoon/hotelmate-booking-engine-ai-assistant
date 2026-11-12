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
    logo_url: Optional[str] = Field(default=None, description="URL of the hotel logo")
    theme: WidgetTheme = Field(default_factory=WidgetTheme)
    chips: list[RecommendationChip] = Field(default_factory=list)


class ChatWidgetConfigCreate(BaseModel):
    hotel_id: Optional[int] = None
    logo_url: Optional[str] = None
    theme: Optional[WidgetTheme] = Field(default_factory=WidgetTheme)
    chips: Optional[list[RecommendationChip]] = Field(default_factory=list)


class ChatWidgetConfigUpdate(BaseModel):
    logo_url: Optional[str] = None
    theme: Optional[WidgetTheme] = None
    chips: Optional[list[RecommendationChip]] = None


class ChatWidgetConfigResponse(ChatWidgetConfig):
    pass
