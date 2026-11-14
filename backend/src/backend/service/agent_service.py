from typing import Any
from backend.models.agent import AgentType

async def get_default_agents_from_db(collection) -> list[dict[str, Any]]:
    """
    Fetches default agents directly from the database where agent_type is 'default'.
    Does not use any fallback in-code list.
    """
    cursor = collection.find({"agent_type": AgentType.DEFAULT.value}).sort("name", 1)
    return await cursor.to_list(length=100)
