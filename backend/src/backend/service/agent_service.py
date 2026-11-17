from typing import Any
from backend.models.agent import AgentType


async def get_specialized_agents_from_db(
    collection, hotel_id: int | None = None
) -> list[dict[str, Any]]:
    """
    Fetches specialized agents directly from the database where agent_type is 'specialized'.
    Optionally filters by hotel_id.
    """
    query: dict[str, Any] = {"agent_type": AgentType.SPECIALIZED.value}
    if hotel_id is not None:
        query["hotel_id"] = hotel_id
    cursor = collection.find(query).sort("name", 1)
    return await cursor.to_list(length=100)
