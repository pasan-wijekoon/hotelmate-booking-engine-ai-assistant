import logging
import os
import re
import shutil
import unicodedata
from pathlib import Path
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


def _agent_folder_name(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name.strip()).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", normalized).strip("_-").lower()
    if not slug:
        raise HTTPException(status_code=422, detail="Agent name must contain letters or numbers.")
    return slug


class CreateAgentTool(BaseModel):
    tool_name: str = Field(min_length=1, max_length=120)
    tool_description: str = Field(min_length=1, max_length=500)
    file_name: str = Field(min_length=1)
    code_snippet: str = ""
    function_location: str | None = None
    approval_status: str = "draft"


class CreateDefaultAgent(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    instructions: str = Field(min_length=1)
    tools: list[CreateAgentTool] = Field(default_factory=list)
    status: str = "draft"


class UpdateDefaultAgent(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    instructions: str = Field(min_length=1)
    tools: list[CreateAgentTool] = Field(default_factory=list)
    status: str = "draft"


class CreateSpecializedAgent(BaseModel):
    hotel_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    instructions: str = Field(min_length=1)
    tools: list[CreateAgentTool] = Field(default_factory=list)
    status: str = "draft"


class UpdateSpecializedAgent(CreateSpecializedAgent):
    hotel_id: int | None = None


def _store_tools(
    agent_id: str,
    tools: list[CreateAgentTool],
    agent_type: str,
    agent_name: str,
    existing_tools: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    root = Path(os.getenv("AGENT_TOOLS_DIR", "data/agent_tools")).resolve()
    existing_by_name = {
        tool.get("tool_name"): tool
        for tool in existing_tools or []
        if tool.get("tool_name")
    }
    saved = []
    for tool in tools:
        name = tool.tool_name.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise HTTPException(status_code=422, detail="Tool names may contain letters, numbers, _ and - only.")
        existing = existing_by_name.get(name)
        function_location = tool.function_location or (
            existing.get("function_location") if existing else None
        )
        code_snippet = tool.code_snippet
        file_name = tool.file_name or (Path(function_location).name if function_location else "")
        if not file_name.lower().endswith(".py") or len(code_snippet.encode()) > MAX_TOOL_CODE_BYTES:
            raise HTTPException(status_code=413, detail="Tool file must be Python and at most 1 MB.")
        category = "default_agents" if agent_type == "default" else "specialized_agents"
        folder = root / category / _agent_folder_name(agent_name)
        folder.mkdir(parents=True, exist_ok=True)
        filename = f"{name}.py"
        if code_snippet:
            (folder / filename).write_text(code_snippet, encoding="utf-8")
        elif function_location:
            filename = Path(function_location).name
            if not filename.endswith(".py"):
                raise HTTPException(status_code=422, detail="Invalid stored tool path.")
        else:
            raise HTTPException(status_code=422, detail="Tool code is required.")
        saved.append({"tool_name": name, "tool_description": tool.tool_description.strip(),
                      "function_location": (Path(category) / _agent_folder_name(agent_name) / filename).as_posix(),
                      "approval_status": tool.approval_status})
    return saved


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


@router.post("/default", status_code=201)
async def create_default_agent(
    payload: CreateDefaultAgent,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    await fetch_logged_user_hotels(authorization)

    tools = []
    names: set[str] = set()
    for tool in payload.tools:
        name = tool.tool_name.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise HTTPException(status_code=422, detail="Tool names may contain letters, numbers, _ and - only.")
        if name in names:
            raise HTTPException(status_code=422, detail="Tool names must be unique within an agent.")
        names.add(name)
        if not tool.file_name.lower().endswith(".py"):
            raise HTTPException(status_code=415, detail="Only Python (.py) files are supported.")
        code = tool.code_snippet
        if len(code.encode("utf-8")) > MAX_TOOL_CODE_BYTES:
            raise HTTPException(status_code=413, detail="Python files must be 1 MB or smaller.")
        tools.append(tool)

    document = {
        "hotel_id": None,
        "agent_type": "default",
        "name": payload.name.strip(),
        "description": payload.description.strip(),
        "instructions": payload.instructions.strip(),
        "status": "live",
        "tools": [tool.model_dump() for tool in tools],
    }
    collection = _get_collection()
    agent_id = __import__("uuid").uuid4().hex
    stored_tools = _store_tools(agent_id, payload.tools, "default", payload.name)
    result = await collection.insert_one({**document, "tools": stored_tools})
    document["_id"] = result.inserted_id
    document["tools"] = stored_tools
    return _serialize_agent(document)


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
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise HTTPException(status_code=422, detail="Tool names may contain letters, numbers, _ and - only.")
        if name in names:
            raise HTTPException(status_code=422, detail="Tool names must be unique within an agent.")
        names.add(name)
        if not tool.file_name.lower().endswith(".py"):
            raise HTTPException(status_code=415, detail="Only Python (.py) files are supported.")
        code = tool.code_snippet
        if len(code.encode("utf-8")) > MAX_TOOL_CODE_BYTES:
            raise HTTPException(status_code=413, detail="Python files must be 1 MB or smaller.")
        tools.append(tool)

    document = {
        "hotel_id": payload.hotel_id,
        "agent_type": "specialized",
        "name": payload.name.strip(),
        "description": payload.description.strip(),
        "instructions": payload.instructions.strip(),
        "status": "draft",
        "tools": [tool.model_dump() for tool in tools],
    }
    collection = _get_collection()
    # Store tool source before inserting the database record so filesystem errors
    # cannot leave behind a partially created agent.
    agent_id = __import__("uuid").uuid4().hex
    stored_tools = _store_tools(agent_id, payload.tools, "specialized", payload.name)
    result = await collection.insert_one({**document, "tools": stored_tools})
    document["_id"] = result.inserted_id
    document["tools"] = stored_tools
    return _serialize_agent(document)


@router.put("/specialized/{agent_id}")
async def update_specialized_agent(agent_id: str, payload: UpdateSpecializedAgent,
                                   authorization: str | None = Header(default=None)) -> dict[str, Any]:
    from bson import ObjectId
    hotels = await fetch_logged_user_hotels(authorization)
    try:
        oid = ObjectId(agent_id)
    except Exception as exc:
        raise HTTPException(status_code=404, detail="Agent not found.") from exc
    collection = _get_collection()
    doc = await collection.find_one({"_id": oid, "agent_type": "specialized"})
    if not doc:
        raise HTTPException(status_code=404, detail="Agent not found.")
    hotel_id = doc.get("hotel_id")
    if not any(h.get("hotelID") == hotel_id for h in hotels):
        raise HTTPException(status_code=403, detail="You do not have access to this hotel.")
    if payload.status not in {"draft", "live", "off"}:
        raise HTTPException(status_code=422, detail="Invalid agent status.")
    tools = _store_tools(agent_id, payload.tools, "specialized", payload.name,
                         existing_tools=doc.get("tools", []))
    for original, updated in zip(payload.tools, tools):
        if original.approval_status not in {"draft", "tested", "approved"}:
            raise HTTPException(status_code=422, detail="Invalid tool status.")
    update = {"name": payload.name.strip(), "description": payload.description.strip(),
              "instructions": payload.instructions.strip(), "status": payload.status, "tools": tools}
    tool_dir = (Path(os.getenv("AGENT_TOOLS_DIR", "data/agent_tools")).resolve()
                / "specialized_agents" / _agent_folder_name(doc.get("name", "")))
    if _agent_folder_name(doc.get("name", "")) != _agent_folder_name(payload.name) and tool_dir.exists():
        shutil.rmtree(tool_dir)
    await collection.update_one({"_id": oid}, {"$set": update})
    return _serialize_agent({**doc, **update})


@router.delete("/specialized/{agent_id}", status_code=204)
async def delete_specialized_agent(agent_id: str, authorization: str | None = Header(default=None)):
    from bson import ObjectId
    hotels = await fetch_logged_user_hotels(authorization)
    try:
        oid = ObjectId(agent_id)
    except Exception as exc:
        raise HTTPException(status_code=404, detail="Agent not found.") from exc
    collection = _get_collection()
    doc = await collection.find_one({"_id": oid, "agent_type": "specialized"})
    if not doc:
        raise HTTPException(status_code=404, detail="Agent not found.")
    if not any(h.get("hotelID") == doc.get("hotel_id") for h in hotels):
        raise HTTPException(status_code=403, detail="You do not have access to this hotel.")
    root = Path(os.getenv("AGENT_TOOLS_DIR", "data/agent_tools")).resolve()
    tool_dir = (root / "specialized_agents" / _agent_folder_name(doc.get("name", ""))).resolve()
    if tool_dir.parent != (root / "specialized_agents").resolve():
        raise HTTPException(status_code=400, detail="Invalid agent tool directory.")
    if tool_dir.exists():
        shutil.rmtree(tool_dir)
    await collection.delete_one({"_id": oid, "agent_type": "specialized"})

