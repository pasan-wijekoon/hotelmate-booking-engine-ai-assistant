"""
Agent and tool catalog definitions.

The runtime deliberately uses one coordinator with a flat catalog of default
and specialized tools. Availability, meal-plan, and rate-plan workers are
independent validators within the coordinator-managed availability flow; they
return structured results and do not route to or call one another. Real
sub-agent delegation or a multi-LLM hub-and-spoke redesign is intentionally not
implemented here.

Default agents are code-defined; live specialized agents are loaded from MongoDB.
The coordinator exposes each descriptor as a delegate_* tool. Worker agents execute
their own descriptor tools through the shared ReAct runtime and return AgentResult.
"""

from dataclasses import dataclass, field
import logging
from typing import Any

from backend.agents.default.Availability_Check_agent import (
    AVAILABILITY_CHECK_AGENT_DESCRIPTION,
    AVAILABILITY_CHECK_AGENT_INSTRUCTIONS,
)
from backend.agents.default.Availability_Suggestion_agent import (
    AVAILABILITY_SUGGESTION_AGENT_DESCRIPTION,
    AVAILABILITY_SUGGESTION_AGENT_INSTRUCTIONS,
)
from backend.agents.default.Hotel_information_agent import (
    HOTEL_INFORMATION_AGENT_DESCRIPTION,
    HOTEL_INFORMATION_AGENT_INSTRUCTIONS,
)
from backend.agents.default.MealPlan_agent import (
    MEAL_PLAN_SELECTION_AGENT_DESCRIPTION,
    MEAL_PLAN_SELECTION_AGENT_INSTRUCTIONS,
)
from backend.agents.default.RatePlan_agent import (
    RATE_PLAN_SELECTION_AGENT_DESCRIPTION,
    RATE_PLAN_SELECTION_AGENT_INSTRUCTIONS,
)
from backend.agents.default.Upselling_agent import (
    UPSELLING_AGENT_DESCRIPTION,
    UPSELLING_AGENT_INSTRUCTIONS,
)
from backend.agents.default.Booking_agent import (
    BOOKING_AGENT_DESCRIPTION,
    BOOKING_AGENT_INSTRUCTIONS,
)
from backend.agents.default.Payment_agent import (
    PAYMENT_AGENT_DESCRIPTION,
    PAYMENT_AGENT_INSTRUCTIONS,
)
from backend.database.database import db_manager
from backend.governance.injection_detector import detect_prompt_injection
from backend.models.documents import AgentDocument, document_dict

from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    validate_description,
)
from backend.tools.default_agent_tools import availability_check_agent_tools
from backend.tools.default_agent_tools import availability_suggestion_agent_tools
from backend.tools.default_agent_tools import ratePlan_Selection_agent_tools
from backend.tools.default_agent_tools import mealplan_selection_agent_tools
from backend.tools.default_agent_tools import upselling_agent_tools
from backend.tools.default_agent_tools import booking_agent_tools
from backend.tools.default_agent_tools import payment_agent_tools
from backend.tools.default_agent_tools import hotel_information_tools


logger = logging.getLogger(__name__)
MAX_SPECIALIZED_INSTRUCTIONS_CHARS = 4_000


@dataclass
class SpecializedLoadResult:
    agents: list["AgentDescriptor"]
    ok: bool
    skipped: list[dict[str, Any]] = field(default_factory=list)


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
    fast_path: bool = False

    def __post_init__(self):
        validate_description(self.description, self.name)


def get_default_agent_catalog(ctx: SessionContext) -> dict[str, AgentDescriptor]:
    """Builds the code-defined agents with their context-bound tools."""

    avail_tools = availability_check_agent_tools.build_tools(ctx)
    suggestion_tools = availability_suggestion_agent_tools.build_tools(ctx)
    rate_tools = ratePlan_Selection_agent_tools.build_tools(ctx)
    meal_tools = mealplan_selection_agent_tools.build_tools(ctx)
    upsell_tools = upselling_agent_tools.build_tools(ctx)
    booking_tools = booking_agent_tools.build_tools(ctx)
    payment_tools = payment_agent_tools.build_tools(ctx)
    hotel_info_tools = hotel_information_tools.build_tools(ctx)

    catalog: dict[str, AgentDescriptor] = {
        "availability_check": AgentDescriptor(
            name="availability_check",
            description=AVAILABILITY_CHECK_AGENT_DESCRIPTION,
            instructions=AVAILABILITY_CHECK_AGENT_INSTRUCTIONS,
            tools=avail_tools,
        ),
        "availability_suggestion": AgentDescriptor(
            name="availability_suggestion",
            description=AVAILABILITY_SUGGESTION_AGENT_DESCRIPTION,
            instructions=AVAILABILITY_SUGGESTION_AGENT_INSTRUCTIONS,
            tools=suggestion_tools,
        ),
        "rate_plan_selection": AgentDescriptor(
            name="rate_plan_selection",
            description=RATE_PLAN_SELECTION_AGENT_DESCRIPTION,
            instructions=RATE_PLAN_SELECTION_AGENT_INSTRUCTIONS,
            tools=rate_tools,
        ),
        "meal_plan_selection": AgentDescriptor(
            name="meal_plan_selection",
            description=MEAL_PLAN_SELECTION_AGENT_DESCRIPTION,
            instructions=MEAL_PLAN_SELECTION_AGENT_INSTRUCTIONS,
            tools=meal_tools,
        ),
        "upselling": AgentDescriptor(
            name="upselling",
            description=UPSELLING_AGENT_DESCRIPTION,
            instructions=UPSELLING_AGENT_INSTRUCTIONS,
            tools=upsell_tools,
        ),
        "booking": AgentDescriptor(
            name="booking",
            description=BOOKING_AGENT_DESCRIPTION,
            instructions=BOOKING_AGENT_INSTRUCTIONS,
            tools=booking_tools,
        ),
        "payment": AgentDescriptor(
            name="payment",
            description=PAYMENT_AGENT_DESCRIPTION,
            instructions=PAYMENT_AGENT_INSTRUCTIONS,
            tools=payment_tools,
        ),
        "hotel_information": AgentDescriptor(
            name="hotel_information",
            description=HOTEL_INFORMATION_AGENT_DESCRIPTION,
            instructions=HOTEL_INFORMATION_AGENT_INSTRUCTIONS,
            tools=hotel_info_tools,
        ),
    }
    return catalog


async def load_specialized_agents(ctx: SessionContext) -> SpecializedLoadResult:
    """Loads active approved specialized agents for this hotel from MongoDB."""
    if ctx.db is None and db_manager.db is None:
        logger.warning(
            "Specialized agents not loaded: database unavailable (hotel_id=%s)",
            ctx.hotel_id,
        )
        return SpecializedLoadResult(agents=[], ok=False)

    try:
        cursor = AgentDocument.find({
            "hotel_id": ctx.hotel_id,
            "agent_type": "specialized",
            "status": "live",
        })
        if hasattr(cursor, "limit"):
            cursor = cursor.limit(100)
    except Exception as exc:
        logger.warning(
            "Specialized agents not loaded: query failed (hotel_id=%s, reason=%s)",
            ctx.hotel_id,
            str(exc),
        )
        return SpecializedLoadResult(agents=[], ok=False)

    agents: list[AgentDescriptor] = []
    skipped: list[dict[str, Any]] = []
    try:
        docs = await cursor.to_list()
        for raw_doc in docs:
            doc = document_dict(raw_doc)
            agent_id = str(doc.get("_id", ""))
            name = str(doc.get("name", "specialized_agent")).strip()
            try:
                instructions = str(doc.get("instructions", "")).strip()
                description = str(doc.get("description", "")).strip()
                if len(instructions) > MAX_SPECIALIZED_INSTRUCTIONS_CHARS:
                    reason = "instructions_too_long"
                    skipped.append({"id": agent_id, "name": name, "reason": reason})
                    logger.warning("Skipping specialized agent id=%s name=%s reason=%s", agent_id, name, reason)
                    continue
                for text, field_name in ((instructions, "instructions"), (description, "description")):
                    injection = detect_prompt_injection(text)
                    if injection.is_injected:
                        reason = f"{field_name}_flagged"
                        skipped.append({"id": agent_id, "name": name, "reason": reason})
                        logger.warning("Skipping specialized agent id=%s name=%s reason=%s", agent_id, name, reason)
                        raise ValueError(reason)

                if "Inputs:" not in description:
                    description += " Inputs: user query. Output: service data."
                approved_tools = load_approved_tools(doc)
                agents.append(
                    AgentDescriptor(
                        name=name or "specialized_agent",
                        description=description,
                        instructions=instructions,
                        tools=approved_tools,
                    )
                )
            except Exception as exc:
                if any(item["id"] == agent_id and item["name"] == name for item in skipped):
                    continue
                reason = f"load_failed:{type(exc).__name__}"
                skipped.append({"id": agent_id, "name": name, "reason": reason})
                logger.warning("Skipping specialized agent id=%s name=%s reason=%s", agent_id, name, reason)
    except Exception as exc:
        logger.warning(
            "Specialized agents not loaded: cursor failed (hotel_id=%s, reason=%s)",
            ctx.hotel_id,
            str(exc),
        )
        return SpecializedLoadResult(agents=[], ok=False, skipped=skipped)

    if not agents and not skipped:
        logger.debug("No live specialized agents for hotel_id=%s", ctx.hotel_id)
    return SpecializedLoadResult(agents=agents, ok=True, skipped=skipped)
