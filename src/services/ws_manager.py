from typing import Any, Dict, Set, DefaultDict
from collections import defaultdict

from fastapi import WebSocket


class WebSocketConnectionManager:
    """Tracks WebSocket connections per user and allows targeted broadcasting."""

    def __init__(self):
        self.active_connections: DefaultDict[str, Set[WebSocket]] = defaultdict(set)

    # PUBLIC_INTERFACE
    async def connect(self, user_id: str, websocket: WebSocket):
        """Register a new websocket for the given user."""
        await websocket.accept()
        self.active_connections[user_id].add(websocket)

    # PUBLIC_INTERFACE
    def disconnect(self, user_id: str, websocket: WebSocket):
        """Remove a websocket from tracking."""
        conns = self.active_connections.get(user_id)
        if conns and websocket in conns:
            conns.remove(websocket)

    # PUBLIC_INTERFACE
    async def broadcast_to_user(self, user_id: str, message: Dict[str, Any]):
        """Send a message to all sockets for a user."""
        conns = self.active_connections.get(user_id, set())
        for ws in list(conns):
            try:
                await ws.send_json(message)
            except Exception:
                # best-effort send
                self.disconnect(user_id, ws)
