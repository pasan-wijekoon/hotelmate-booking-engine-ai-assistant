"""
Dynamic Agent & Tool Catalog for Coordinator orchestration.
Reads from default agent specifications and active hotel specialized agents in MongoDB.
No hardcoded routing tables, keywords, or classifiers.
"""

from dataclasses import dataclass, field
from typing import Any

from backend.db.database import db_manager

from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    validate_description,
)
from backend.tools.default_agent_tools import availability_check_agent_tools
from backend.tools.default_agent_tools import ratePlan_Selection_agent_tools
from backend.tools.default_agent_tools import mealplan_selection_agent_tools
from backend.tools.default_agent_tools import Upselling_agent_tools as upselling_agent_tools
from backend.tools.default_agent_tools import booking_agent_tools
from backend.tools.default_agent_tools import payment_agent_tools
from backend.tools.default_agent_tools import hotel_information_tools


def load_approved_tools(doc: dict[str, Any]) -> list[ToolDefinition]:
    """Lazily loads specialized tool support only for live specialized agents."""
    from backend.tools.specialized_agents.runtime import load_approved_tools as runtime_loader

    return runtime_loader(doc)


@dataclass
class AgentDescriptor:
    name: str
    description: str
    instructions: str
    tools: list[ToolDefinition] = field(default_factory=list)

    def __post_init__(self):
        validate_description(self.description, self.name)


def get_default_agent_catalog(ctx: SessionContext) -> dict[str, AgentDescriptor]:
    """Builds the 7 default agents with their context-bound tools."""

    avail_tools = availability_check_agent_tools.build_tools(ctx)
    rate_tools = ratePlan_Selection_agent_tools.build_tools(ctx)
    meal_tools = mealplan_selection_agent_tools.build_tools(ctx)
    upsell_tools = upselling_agent_tools.build_tools(ctx)
    booking_tools = booking_agent_tools.build_tools(ctx)
    payment_tools = payment_agent_tools.build_tools(ctx)
    hotel_info_tools = hotel_information_tools.build_tools(ctx)

    catalog: dict[str, AgentDescriptor] = {
        "availability_check": AgentDescriptor(
            name="availability_check",
            description=(
                "Checks whether hotel room types have inventory for given dates and party size. "
                "Inputs: check_in (ISO date), check_out (ISO date), adults (int), children (int), room_type_id (optional int). "
                "Output: room inventory status and suitable room types."
            ),
            instructions="Check room availability and list available room types. Do not invent rooms.",
            tools=avail_tools,
        ),
        "rate_plan_selection": AgentDescriptor(
            name="rate_plan_selection",
            description=(
                "Offers and calculates rates for chosen room types and dates. "
                "Inputs: check_in (ISO date), check_out (ISO date), room_type_id (int), rate_plan_id (optional int). "
                "Output: rate calculations, daily rates, and pricing totals."
            ),
            instructions="Offer live rate plans and calculate accurate prices via PMS. Do not invent rates.",
            tools=rate_tools,
        ),
        "meal_plan_selection": AgentDescriptor(
            name="meal_plan_selection",
            description=(
                "Presents and selects meal plans associated with the booking. "
                "Inputs: meal_plan_id (optional int). "
                "Output: available meal plan options and meal inclusions."
            ),
            instructions="Offer hotel meal plans. Remind coordinator if recalculation is needed.",
            tools=meal_tools,
        ),
        "upselling": AgentDescriptor(
            name="upselling",
            description=(
                "Offers hotel package add-ons such as spa, tours, and airport transfers. "
                "Inputs: stay_nights (optional int). "
                "Output: optional package add-ons and prices."
            ),
            instructions="Offer optional packages. Accept guest refusal gracefully.",
            tools=upsell_tools,
        ),
        "booking": AgentDescriptor(
            name="booking",
            description=(
                "Builds booking summaries, re-checks availability before confirmation, and creates tentative reservations. "
                "Inputs: booking summary details, guest contact info. "
                "Output: tentative reservation confirmation."
            ),
            instructions="Validate guest details, re-check rates live, and prepare booking summary.",
            tools=booking_tools,
        ),
        "payment": AgentDescriptor(
            name="payment",
            description=(
                "Generates hosted PayPlus payment links for confirmed tentative reservations. "
                "Inputs: confirmed booking summary, order ID. "
                "Output: PayPlus checkout URL."
            ),
            instructions="Generate secure PayPlus payment session for confirmed bookings.",
            tools=payment_tools,
        ),
        "hotel_information": AgentDescriptor(
            name="hotel_information",
            description=(
                "Answers questions regarding hotel amenities, check-in policies, location, and facilities. "
                "Inputs: question (str), language (optional str). "
                "Output: answers grounded in verified hotel documentation."
            ),
            instructions="Answer hotel knowledge questions using indexed documentation.",
            tools=hotel_info_tools,
        ),
    }
    return catalog


async def load_specialized_agents(ctx: SessionContext) -> list[AgentDescriptor]:
    """Loads active approved specialized agents for this hotel from MongoDB."""
    db = ctx.db if ctx.db is not None else db_manager.db
    if db is None:
        return []

    collection = db["agents"]
    cursor = collection.find({
        "hotel_id": ctx.hotel_id,
        "agent_type": "specialized",
        "status": "live",
    })
    agents = []
    async for doc in cursor:
        desc = doc.get("description", "")
        if "Inputs:" not in desc:
            desc += " Inputs: user query. Output: service data."
        approved_tools = load_approved_tools(doc)
        agents.append(
            AgentDescriptor(
                name=doc.get("name", "specialized_agent"),
                description=desc,
                instructions=doc.get("instructions", ""),
                tools=approved_tools,
            )
        )
    return agents
