import logging
from typing import Any
from fastapi import APIRouter, Header, HTTPException, Query

from backend.db.database import db_manager
from backend.service.pms_hotel_service import fetch_logged_user_hotels
from backend.service.agent_service import (
    get_default_agents_from_db,
    get_specialized_agents_from_db,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/control-panel/agents", tags=["Control Panel Agents"])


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

