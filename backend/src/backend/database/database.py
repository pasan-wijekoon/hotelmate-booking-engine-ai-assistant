import logging
from typing import Optional
from pymongo import AsyncMongoClient
from beanie import init_beanie
from backend.config import MONGODB_URL, MONGODB_DB_NAME

logger = logging.getLogger(__name__)


class MongoDBManager:
    client: Optional[AsyncMongoClient] = None
    db: Optional[object] = None


db_manager = MongoDBManager()


async def connect_to_mongo() -> None:
    """Initialize MongoDB async client connection and verify with ping."""
    logger.info(f"Connecting to MongoDB at {MONGODB_URL} (db: {MONGODB_DB_NAME})...")
    try:
        db_manager.client = AsyncMongoClient(
            MONGODB_URL,
            serverSelectionTimeoutMS=5000,
        )
        db_manager.db = db_manager.client[MONGODB_DB_NAME]
        # Verify connection
        await db_manager.client.admin.command("ping")
        from backend.models.documents import DOCUMENT_MODELS
        await init_beanie(database=db_manager.db, document_models=DOCUMENT_MODELS)
        from backend.database.indexes import create_indexes
        await create_indexes(db_manager.db)
        logger.info("Successfully connected to MongoDB.")
    except Exception as e:
        logger.warning(f"Could not connect to MongoDB: {e}. Running in degraded state.")


async def close_mongo_connection() -> None:
    """Close MongoDB connection gracefully."""
    if db_manager.client is not None:
        logger.info("Closing MongoDB connection...")
        db_manager.client.close()
        db_manager.client = None
        db_manager.db = None
        logger.info("MongoDB connection closed.")


def get_database():
    """Get the active database instance."""
    if db_manager.db is None:
        raise RuntimeError("Database connection has not been initialized.")
    return db_manager.db


def get_client() -> AsyncMongoClient:
    """Get the active MongoDB client instance."""
    if db_manager.client is None:
        raise RuntimeError("MongoDB client has not been initialized.")
    return db_manager.client
