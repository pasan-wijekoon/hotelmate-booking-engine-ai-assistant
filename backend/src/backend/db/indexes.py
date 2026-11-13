import logging
from pymongo import ASCENDING, DESCENDING, IndexModel
from motor.motor_asyncio import AsyncIOMotorDatabase

logger = logging.getLogger(__name__)

# Index definitions according to HotelMate NoSQL Database Design rules
INDEX_DEFINITIONS: dict[str, list[IndexModel]] = {

    # 1. chatwidget_config: Unique { hotel_id }
    "chatwidget_config": [
        IndexModel([("hotel_id", ASCENDING)], unique=True, name="idx_chatwidget_config_hotel_id_unique"),
    ],

    # 2. agents: Unique { hotel_id, name }
    "agents": [
        IndexModel(
            [("hotel_id", ASCENDING), ("name", ASCENDING)],
            unique=True,
            name="idx_agents_hotel_id_name_unique",
        ),
    ],

    # 3. chat_sessions: Unique composite { hotel_id, session_id }
    "chat_sessions": [
        IndexModel(
            [("hotel_id", ASCENDING), ("session_id", ASCENDING)],
            unique=True,
            name="idx_chat_sessions_hotel_session_unique",
        ),
    ],

    # 4. agent_states:
    #    - Unique { hotel_id, idempotency_key }
    #    - { hotel_id, session_id }
    #    - { hotel_id, recovery_status }
    "agent_states": [
        IndexModel(
            [("hotel_id", ASCENDING), ("idempotency_key", ASCENDING)],
            unique=True,
            name="idx_agent_states_hotel_idempotency_unique",
        ),
        IndexModel(
            [("hotel_id", ASCENDING), ("session_id", ASCENDING)],
            name="idx_agent_states_hotel_session",
        ),
        IndexModel(
            [("hotel_id", ASCENDING), ("recovery_status", ASCENDING)],
            name="idx_agent_states_hotel_recovery",
        ),
    ],
    
    # 5. audit_logs: { hotel_id, created_at: -1 }
    "audit_logs": [
        IndexModel(
            [("hotel_id", ASCENDING), ("created_at", DESCENDING)],
            name="idx_audit_logs_hotel_created_at_desc",
        ),
    ],

    # 6. hotel_information: Hotel-scoped source list
    "hotel_information": [
        IndexModel(
            [("hotel_id", ASCENDING), ("created_at", DESCENDING)],
            name="idx_hotel_information_hotel_created_at_desc",
        ),
    ],
}


async def create_indexes(db: AsyncIOMotorDatabase) -> None:
    """Create all required compound and unique indexes for the platform collections."""
    logger.info("Initializing MongoDB indexes...")
    for collection_name, indexes in INDEX_DEFINITIONS.items():
        try:
            collection = db[collection_name]
            result = await collection.create_indexes(indexes)
            logger.info(f"Created indexes for collection '{collection_name}': {result}")
        except Exception as e:
            logger.error(f"Failed to create indexes for collection '{collection_name}': {e}")
