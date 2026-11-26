import logging

from pymongo import ASCENDING, DESCENDING, IndexModel

logger = logging.getLogger(__name__)


def _normalize_index_keys(raw_keys: object) -> list[tuple[str, int]]:
    """Normalize Motor and IndexModel key representations for comparison."""
    if isinstance(raw_keys, dict):
        return [(str(field), int(direction)) for field, direction in raw_keys.items()]
    if isinstance(raw_keys, (list, tuple)):
        normalized = []
        for item in raw_keys:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                normalized.append((str(item[0]), int(item[1])))
        return normalized
    return []

# ---------------------------------------------------------------------------
# Index definitions — aligned with Hotelmate_Database_Design.md
#
# Authentication is fully delegated to the HotelMate PMS; there is no local
# `users` collection, so no indexes are created for it.
# The `hotel_policy_index` (vector store) lives in ChromaDB — its indexes are
# managed by the RAG pipeline, not here.
# ---------------------------------------------------------------------------

INDEX_DEFINITIONS: dict[str, list[IndexModel]] = {

    # 3.1  chatwidget_config
    #      Unique { hotel_id }
    "chatwidget_config": [
        IndexModel(
            [("hotel_id", ASCENDING)],
            unique=True,
            name="idx_chatwidget_config_hotel_id_unique",
        ),
    ],

    # 3.2  agents
    #      Unique { hotel_id, name }
    #      { hotel_id, agent_type, status }  — coordinator loads live specialized agents
    "agents": [
        IndexModel(
            [("hotel_id", ASCENDING), ("name", ASCENDING)],
            unique=True,
            name="idx_agents_hotel_name_unique",
        ),
        IndexModel(
            [("hotel_id", ASCENDING), ("agent_type", ASCENDING), ("status", ASCENDING)],
            name="idx_agents_hotel_type_status",
        ),
    ],

    # 3.3  chat_sessions
    #      Unique { hotel_id, session_id }             — composite key
    #      { hotel_id, coordinator_status, last_active_at } — cleanup job finds idle/failed
    #      { hotel_id, rating, started_at }            — control panel low-rated chat filter
    "chat_sessions": [
        IndexModel(
            [("hotel_id", ASCENDING), ("session_id", ASCENDING)],
            unique=True,
            name="idx_chat_sessions_hotel_session_unique",
        ),
        IndexModel(
            [
                ("hotel_id", ASCENDING),
                ("coordinator_status", ASCENDING),
                ("last_active_at", ASCENDING),
            ],
            name="idx_chat_sessions_hotel_coordinator_active",
        ),
        IndexModel(
            [("hotel_id", ASCENDING), ("rating", ASCENDING), ("started_at", ASCENDING)],
            name="idx_chat_sessions_hotel_rating_started",
        ),
    ],

    # 3.4  agent_states
    #      Unique { hotel_id, session_id }
    #      Unique { hotel_id, booking_flow.idempotency_key }  — sparse / partial
    #      { hotel_id, booking_flow.recovery_status }
    "agent_states": [
        IndexModel(
            [("hotel_id", ASCENDING), ("session_id", ASCENDING)],
            unique=True,
            name="idx_agent_states_hotel_session_unique",
        ),
        IndexModel(
            [("hotel_id", ASCENDING), ("booking_flow.idempotency_key", ASCENDING)],
            unique=True,
            partialFilterExpression={
                "booking_flow.idempotency_key": {"$type": "string", "$gt": ""}
            },
            name="idx_agent_states_hotel_idempotency_unique",
        ),
        IndexModel(
            [("hotel_id", ASCENDING), ("booking_flow.recovery_status", ASCENDING)],
            name="idx_agent_states_hotel_recovery",
        ),
    ],

    # 3.5  audit_logs
    #      { hotel_id, created_at: -1 }
    "audit_logs": [
        IndexModel(
            [("hotel_id", ASCENDING), ("created_at", DESCENDING)],
            name="idx_audit_logs_hotel_created_at_desc",
        ),
    ],

    # 3.7  hotel_information
    #      Unique { hotel_id, name, language, version_no }
    #      { hotel_id, status }
    #      { hotel_id, indexing.status }
    #      { hotel_id, file.sha256 }
    "hotel_information": [
        IndexModel(
            [
                ("hotel_id", ASCENDING),
                ("name", ASCENDING),
                ("language", ASCENDING),
                ("version_no", ASCENDING),
            ],
            unique=True,
            name="idx_hotel_information_hotel_name_lang_version_unique",
        ),
        IndexModel(
            [("hotel_id", ASCENDING), ("status", ASCENDING)],
            name="idx_hotel_information_hotel_status",
        ),
        IndexModel(
            [("hotel_id", ASCENDING), ("indexing.status", ASCENDING)],
            name="idx_hotel_information_hotel_indexing_status",
        ),
        IndexModel(
            [("hotel_id", ASCENDING), ("file.sha256", ASCENDING)],
            name="idx_hotel_information_hotel_sha256",
        ),
    ],
}


async def create_indexes(db) -> None:
    """Reconcile configured index declarations for Beanie-backed collections."""
    logger.info("Creating Beanie indexes for configured persistence documents...")
    for collection_name, indexes in INDEX_DEFINITIONS.items():
        collection = db[collection_name]
        try:
            existing = await collection.index_information()
            for index in indexes:
                spec = index.document
                name = spec["name"]
                info = existing.get(name)
                if info is not None and (
                    _normalize_index_keys(info.get("key", [])) != _normalize_index_keys(spec["key"])
                    or info.get("unique", False) != spec.get("unique", False)
                    or info.get("partialFilterExpression") != spec.get("partialFilterExpression")
                ):
                    await collection.drop_index(name)
                for old_name, old_info in existing.items():
                    if old_name not in {name, "_id_"} and _normalize_index_keys(old_info.get("key", [])) == _normalize_index_keys(spec["key"]):
                        await collection.drop_index(old_name)
            await collection.create_indexes(indexes)
        except Exception as exc:
            logger.error("Could not reconcile indexes for '%s': %s", collection_name, exc)
