import logging
from typing import Any
from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from backend.db.database import db_manager
from backend.service.pms_hotel_service import fetch_logged_user_hotels
from backend.service.agent_service import (
    get_default_agents_from_db,
    get_specialized_agents_from_db,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/control-panel/agents", tags=["Control Panel Agents"])
MAX_TOOL_CODE_BYTES = 1024 * 1024


class CreateAgentTool(BaseModel):
    tool_name: str = Field(min_length=1, max_length=120)
    tool_description: str = Field(min_length=1, max_length=500)
    file_name: str = Field(min_length=1)
    code_snippet: str = Field(min_length=1)


class CreateSpecializedAgent(BaseModel):
    hotel_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    instructions: str = Field(min_length=1)
    tools: list[CreateAgentTool] = Field(default_factory=list)


def _get_collection():
    if db_manager.db is None:
        raise HTTPException(status_code=503, detail="Database connection is not available.")
    return db_manager.db["agents"]


def _serialize_agent(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]) if "_id" in doc else None,
        "hotel_id": doc.get("hotel_id"),
        "agent_type": doc.get("agent_type"),
        "name": doc.get("name"),
        "description": doc.get("description"),
        "instructions": doc.get("instructions"),
        "status": doc.get("status"),
        "tools": [
            {
                "tool_name": tool.get("tool_name"),
                "tool_description": tool.get("tool_description"),
                "function_location": tool.get("function_location"),
                "code_snippet": tool.get("code_snippet"),
                "approval_status": tool.get("approval_status"),
            }
            for tool in doc.get("tools", [])
        ],
    }


@router.get("/default")
async def list_default_agents(
    authorization: str | None = Header(default=None),
) -> list[dict[str, Any]]:
    """
    Returns default agents queried directly from database where agent_type is 'default'.
    Requires authenticated control panel user.
    """
    # Verifies that the bearer token is valid by authenticating with PMS
    await fetch_logged_user_hotels(authorization)

    collection = _get_collection()
    agents = await get_default_agents_from_db(collection)
    return [_serialize_agent(agent) for agent in agents]


@router.get("/specialized")
async def list_specialized_agents(
    hotel_id: int | None = Query(default=None, description="Filter by hotel ID"),
    authorization: str | None = Header(default=None),
) -> list[dict[str, Any]]:
    """
    Returns specialized agents queried directly from database where agent_type is 'specialized'.
    Optionally filtered by hotel_id.
    Requires authenticated control panel user.
    """
    # Verifies that the bearer token is valid by authenticating with PMS
    await fetch_logged_user_hotels(authorization)

    collection = _get_collection()
    agents = await get_specialized_agents_from_db(collection, hotel_id=hotel_id)
    return [_serialize_agent(agent) for agent in agents]


@router.post("/specialized", status_code=201)
async def create_specialized_agent(
    payload: CreateSpecializedAgent,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    hotels = await fetch_logged_user_hotels(authorization)
    if not any(hotel.get("hotelID") == payload.hotel_id for hotel in hotels):
        raise HTTPException(status_code=403, detail="You do not have access to this hotel.")

    tools = []
    names: set[str] = set()
    for tool in payload.tools:
        name = tool.tool_name.strip()
        if name in names:
            raise HTTPException(status_code=422, detail="Tool names must be unique within an agent.")
        names.add(name)
        if not tool.file_name.lower().endswith(".py"):
            raise HTTPException(status_code=415, detail="Only Python (.py) files are supported.")
        code = tool.code_snippet
        if len(code.encode("utf-8")) > MAX_TOOL_CODE_BYTES:
            raise HTTPException(status_code=413, detail="Python files must be 1 MB or smaller.")
        tools.append({
            "tool_name": name,
            "tool_description": tool.tool_description.strip(),
            "function_location": tool.file_name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1],
            "code_snippet": code,
            "approval_status": "draft",
        })

    document = {
        "hotel_id": payload.hotel_id,
        "agent_type": "specialized",
        "name": payload.name.strip(),
        "description": payload.description.strip(),
        "instructions": payload.instructions.strip(),
        "status": "draft",
        "tools": tools,
    }
    collection = _get_collection()
    result = await collection.insert_one(document)
    document["_id"] = result.inserted_id
    return _serialize_agent(document)

