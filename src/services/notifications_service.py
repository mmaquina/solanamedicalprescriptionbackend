import logging
from typing import Any, Dict, Optional, TYPE_CHECKING

from src.db.mongo import get_db

if TYPE_CHECKING:
    from src.services.ws_manager import WebSocketConnectionManager

logger = logging.getLogger("notifications")


class NotificationsService:
    """Simple notification logger and DB storer. Optionally integrates with a WebSocket manager."""

    def __init__(self, ws_manager: Optional["WebSocketConnectionManager"] = None):
        self.ws_manager = ws_manager

    # PUBLIC_INTERFACE
    async def notify_user(self, user_id: str, event: str, payload: Dict[str, Any]) -> None:
        """Persist a notification and send via WebSocket if available."""
        db = get_db()
        doc = {"user_id": user_id, "event": event, "payload": payload}
        await db["notifications"].insert_one(doc)
        logger.info(f"Notification for {user_id}: {event} {payload}")
        if self.ws_manager:
            await self.ws_manager.broadcast_to_user(user_id, {"event": event, "payload": payload})
