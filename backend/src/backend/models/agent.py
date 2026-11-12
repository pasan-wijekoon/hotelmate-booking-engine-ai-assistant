from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator
from backend.models.common import MongoBaseModel, PyObjectId


class AgentType(str, Enum):
    SUPERVISOR = "supervisor"
    DEFAULT = "default"
    SPECIALIZED = "specialized"


class AgentStatus(str, Enum):
    DRAFT = "draft"
    LIVE = "live"
    OFF = "off"


class ToolApprovalStatus(str, Enum):
    DRAFT = "draft"
    TESTED = "tested"
    APPROVED = "approved"


class AgentTool(BaseModel):
    tool_name: str = Field(..., min_length=1, description="Python function name")
    tool_description: str = Field(..., min_length=1, description="Tool description for LLM")
    function_location: str = Field(..., min_length=1, description="Module path of the function")
    approval_status: ToolApprovalStatus = Field(
        default=ToolApprovalStatus.DRAFT,
        description="Only approved tools run"
    )


class Agent(MongoBaseModel):
    id: Optional[PyObjectId] = Field(default=None, alias="_id")
    hotel_id: Optional[int] = Field(
        default=None,
        description="Null for supervisor and default agents; specific int for specialized hotel agents"
    )
    agent_type: AgentType = Field(..., description="Type of agent")
    name: str = Field(..., min_length=1, description="Unique name within the hotel")
    description: str = Field(..., max_length=500, description="Maximum 500 characters")
    instructions: str = Field(..., description="Agent system prompt / instructions")
    location: Optional[str] = Field(
        default=None,
        description="Module path of agent code (e.g., 'agents.booking'). Null for specialized agents"
    )
    status: AgentStatus = Field(default=AgentStatus.DRAFT, description="Current agent status")
    tools: list[AgentTool] = Field(default_factory=list, description="Tools this agent may call")

    @field_validator("tools")
    @classmethod
    def validate_unique_tools(cls, tools: list[AgentTool]) -> list[AgentTool]:
        names = [t.tool_name for t in tools]
        if len(names) != len(set(names)):
            raise ValueError("Tool names must be unique within an agent")
        return tools


class AgentCreate(BaseModel):
    hotel_id: Optional[int] = None
    agent_type: AgentType = AgentType.SPECIALIZED
    name: str = Field(..., min_length=1)
    description: str = Field(..., max_length=500)
    instructions: str = Field(...)
    location: Optional[str] = None
    status: AgentStatus = AgentStatus.DRAFT
    tools: list[AgentTool] = Field(default_factory=list)

    @field_validator("tools")
    @classmethod
    def validate_unique_tools(cls, tools: list[AgentTool]) -> list[AgentTool]:
        names = [t.tool_name for t in tools]
        if len(names) != len(set(names)):
            raise ValueError("Tool names must be unique within an agent")
        return tools


class AgentUpdate(BaseModel):
    description: Optional[str] = Field(default=None, max_length=500)
    instructions: Optional[str] = None
    status: Optional[AgentStatus] = None
    tools: Optional[list[AgentTool]] = None

    @field_validator("tools")
    @classmethod
    def validate_unique_tools(cls, tools: Optional[list[AgentTool]]) -> Optional[list[AgentTool]]:
        if tools is None:
            return tools
        names = [t.tool_name for t in tools]
        if len(names) != len(set(names)):
            raise ValueError("Tool names must be unique within an agent")
        return tools


class AgentResponse(Agent):
    pass
