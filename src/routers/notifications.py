from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from src.core.security import decode_token
from src.services.ws_manager import WebSocketConnectionManager

router = APIRouter()
ws_manager = WebSocketConnectionManager()


@router.get(
    "/ping",
    summary="Ping notifications",
    operation_id="notifications_ping",
)
async def ping():
    """
    Simple notification service ping endpoint.
    """
    return JSONResponse({"status": "ok"})


@router.websocket("/ws")
async def notifications_ws(websocket: WebSocket, token: str = Query(..., description="JWT access token in query")):
    """
    WebSocket endpoint to receive notifications.

    Usage:
        ws://<host>/notifications/ws?token=<JWT>
    """
    user_id = None
    try:
        payload = decode_token(token)
        user_id = payload.get("sub")
        if not user_id:
            await websocket.close(code=4401)
            return
        await ws_manager.connect(user_id, websocket)
        while True:
            # Keep the connection alive; we don't require client messages
            await websocket.receive_text()
    except WebSocketDisconnect:
        if user_id:
            ws_manager.disconnect(user_id, websocket)
    except Exception:
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
