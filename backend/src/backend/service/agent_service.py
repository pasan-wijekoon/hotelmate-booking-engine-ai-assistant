from typing import Any

# agent_type is always "specialized" for DB-stored agents.
# The coordinator and default agents live in code and are never persisted.
_SPECIALIZED = "specialized"


async def get_specialized_agents_from_db(
    collection, hotel_id: int | None = None
) -> list[dict[str, Any]]:
    """
    Fetches specialized agents directly from the database where agent_type is 'specialized'.
    Optionally filters by hotel_id.
    """
    query: dict[str, Any] = {"agent_type": _SPECIALIZED}
    if hotel_id is not None:
        query["hotel_id"] = hotel_id
    from backend.models.documents import document_dict
    cursor = collection.find(query).sort("name")
    if hasattr(cursor, "limit"):
        cursor = cursor.limit(100)
    docs = await cursor.to_list()
    return [document_dict(doc) if hasattr(doc, "model_dump") else doc for doc in docs]
