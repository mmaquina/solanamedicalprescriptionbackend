"""
MongoDB client initialization and access utilities.

This module initializes the Motor (async) client at application startup using the
connection values provided by Settings (loaded from environment and .env).

Environment variables required:
- MONGODB_URL
- MONGODB_DB

See src/core/config.py for full configuration details.
"""
import logging
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING

from src.core.config import Settings

logger = logging.getLogger("mongo")

_client: Optional[AsyncIOMotorClient] = None
_db: Optional[AsyncIOMotorDatabase] = None


# PUBLIC_INTERFACE
async def connect_to_mongo(settings: Settings) -> None:
    """Initialize MongoDB connection and create indexes.

    Performs a 'ping' command to verify connectivity after the client is created.
    Safe to call multiple times; will only connect once.
    """
    global _client, _db
    if _client is not None and _db is not None:
        return

    if not settings.mongodb_url:
        raise ValueError("MONGODB_URL is not configured")
    if not settings.mongodb_db:
        raise ValueError("MONGODB_DB is not configured")

    # Create client
    _client = AsyncIOMotorClient(settings.mongodb_url)
    _db = _client[settings.mongodb_db]

    # Validate connection
    try:
        await _db.command("ping")
        logger.info("Connected to MongoDB database '%s'", settings.mongodb_db)
    except Exception as exc:
        # Clean up on failure
        logger.exception("Failed to connect to MongoDB: %s", exc)
        try:
            _client.close()
        finally:
            _client = None
            _db = None
        raise

    # Indexes
    await _db["users"].create_index([("email", ASCENDING)], unique=True)
    await _db["prescriptions"].create_index([("doctor_id", ASCENDING)])
    await _db["prescriptions"].create_index([("status", ASCENDING)])
    await _db["notifications"].create_index([("user_id", ASCENDING)])


# PUBLIC_INTERFACE
async def close_mongo_connection() -> None:
    """Close MongoDB connection."""
    global _client, _db
    if _client is not None:
        _client.close()
        _client = None
        _db = None
        logger.info("MongoDB connection closed.")


# PUBLIC_INTERFACE
def get_db() -> AsyncIOMotorDatabase:
    """Return the active database instance.

    Raises:
        RuntimeError: if the DB connection has not been initialized yet.
    """
    if _db is None:
        raise RuntimeError("MongoDB is not initialized. Ensure connect_to_mongo() is called on startup.")
    return _db
