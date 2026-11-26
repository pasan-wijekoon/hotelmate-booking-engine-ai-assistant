import logging

from pymongo import ASCENDING, DESCENDING, IndexModel
from motor.motor_asyncio import AsyncIOMotorDatabase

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


async def create_indexes(db: AsyncIOMotorDatabase) -> None:
    """Create all required compound and unique indexes for the platform collections."""
    logger.info("Initializing MongoDB indexes...")
    for collection_name, indexes in INDEX_DEFINITIONS.items():
        try:
            collection = db[collection_name]
            existing_indexes = await collection.index_information()

            for index in indexes:
                index_document = index.document
                index_name = index_document["name"]
                expected_keys = _normalize_index_keys(index_document["key"])

                existing = existing_indexes.get(index_name)
                if existing is not None:
                    existing_keys = _normalize_index_keys(existing.get("key", []))
                    existing_options = {
                        "unique": existing.get("unique", False),
                        "partialFilterExpression": existing.get("partialFilterExpression"),
                    }
                    desired_options = {
                        "unique": index_document.get("unique", False),
                        "partialFilterExpression": index_document.get("partialFilterExpression"),
                    }
                    if existing_keys != expected_keys or existing_options != desired_options:
                        logger.warning(
                            "Dropping stale index '%s' on '%s' with keys %s/options %s; "
                            "expected keys %s/options %s.",
                            index_name,
                            collection_name,
                            existing_keys,
                            existing_options,
                            expected_keys,
                            desired_options,
                        )
                        await collection.drop_index(index_name)

                for existing_name, existing_info in existing_indexes.items():
                    if existing_name == index_name or existing_name == "_id_":
                        continue
                    if _normalize_index_keys(existing_info.get("key", [])) == expected_keys:
                        logger.warning(
                            "Dropping legacy index '%s' on '%s' because keys %s conflict "
                            "with desired index '%s'.",
                            existing_name,
                            collection_name,
                            expected_keys,
                            index_name,
                        )
                        await collection.drop_index(existing_name)

            result = await collection.create_indexes(indexes)
            logger.info(f"Created indexes for '{collection_name}': {result}")
        except Exception as e:
            logger.error(f"Failed to create indexes for '{collection_name}': {e}")
