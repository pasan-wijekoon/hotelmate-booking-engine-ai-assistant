from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from backend.models.common import MongoBaseModel, PyObjectId


class AgentStatus(str, Enum):
    DRAFT = "draft"
    LIVE = "live"
    OFF = "off"


class AgentType(str, Enum):
    SUPERVISOR = "supervisor"
    DEFAULT = "default"
    SPECIALIZED = "specialized"


class ToolApprovalStatus(str, Enum):
    DRAFT = "draft"
    TESTED = "tested"
    APPROVED = "approved"


class AgentTool(BaseModel):
    """
    One tool that a specialized agent may call.

    The coordinator and default agents are part of the codebase and are NOT
    stored in the database, so there is no need for a separate tool type for
    them. Only specialized-agent tools are persisted here.
    """

    tool_name: str = Field(
        ...,
        min_length=1,
        description="Python function name — unique within the agent (enforced by validate_unique_tools)",
    )
    tool_description: str = Field(
        ...,
        min_length=1,
        description="Description the agent reads to decide whether to use the tool",
    )
    function_location: str = Field(
        ...,
        min_length=1,
        description="Module path of the function, e.g. 'tools.pms.check_availability'",
    )
    approval_status: ToolApprovalStatus = Field(
        default=ToolApprovalStatus.DRAFT,
        description="Only 'approved' tools run",
    )


class DefaultAgentTool(AgentTool):
    """Tool embedded in a platform-wide default agent."""


class Agent(MongoBaseModel):
    """
    One document per specialized agent.

    The coordinator agent and the default agents (availability check, rate plan
    selection, meal plan selection, hotel information, upselling, booking,
    payment) are NOT stored here — they are part of the codebase and ship with
    each platform release. Only specialized agents built by an Owner appear in
    this collection, so `agent_type` is always 'specialized'.
    """

    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    hotel_id: int = Field(
        ...,
        description="Required — every agent in this collection belongs to exactly one hotel",
    )
    agent_type: str = Field(
        default="specialized",
        description="Always 'specialized'. Stored so the coordinator can filter and to allow future types",
    )
    name: str = Field(..., min_length=1, description="Unique within the hotel")
    description: str = Field(
        ...,
        max_length=500,
        description="Up to 500 characters — the coordinator reads it to choose which agent to call",
    )
    instructions: str = Field(..., description="The agent's system prompt")
    status: AgentStatus = Field(default=AgentStatus.DRAFT, description="draft | live | off")
    tools: list[AgentTool] = Field(default_factory=list, description="Tools this agent may call")

    @field_validator("tools")
    @classmethod
    def validate_unique_tools(cls, tools: list[AgentTool]) -> list[AgentTool]:
        names = [t.tool_name for t in tools]
        if len(names) != len(set(names)):
            raise ValueError("Tool names must be unique within an agent")
        return tools


class DefaultAgent(Agent):
    """Platform-wide agent template, not scoped to a hotel."""

    hotel_id: Optional[int] = Field(default=None, description="Default agents are not hotel-scoped")
    agent_type: AgentType = Field(default=AgentType.DEFAULT)
    tools: list[DefaultAgentTool] = Field(default_factory=list)

    @field_validator("hotel_id")
    @classmethod
    def validate_hotel_id(cls, v):
        if v is not None:
            raise ValueError("Default agents cannot have a hotel_id")
        return v


class AgentCreate(BaseModel):
    """Payload to create a new specialized agent."""

    hotel_id: int = Field(..., gt=0)
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(..., min_length=1, max_length=500)
    instructions: str = Field(..., min_length=1)
    tools: list[AgentTool] = Field(default_factory=list)
    status: AgentStatus = AgentStatus.DRAFT


class AgentUpdate(BaseModel):
    """Payload to update an existing specialized agent."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, min_length=1, max_length=500)
    instructions: Optional[str] = Field(default=None, min_length=1)
    tools: Optional[list[AgentTool]] = None
    status: Optional[AgentStatus] = None
