import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRouter
from starlette.responses import JSONResponse

from src.core.config import get_settings
from src.db.mongo import close_mongo_connection, connect_to_mongo
from src.routers import auth, notifications, prescriptions, solana

# Initialize logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("backend_api")

app = FastAPI(
    title="Solana Prescription Backend API",
    description=(
        "Backend server providing REST APIs for prescription management, "
        "user authentication with roles (doctor/pharmacist), MongoDB data storage, "
        "Solana transaction submission and status queries, and notification stubs."
    ),
    version="0.1.0",
    openapi_tags=[
        {"name": "health", "description": "Service health and info"},
        {"name": "auth", "description": "Authentication and user management"},
        {"name": "prescriptions", "description": "Prescription CRUD and verification"},
        {"name": "solana", "description": "Solana Web3 JSON-RPC operations"},
        {"name": "notifications", "description": "Notification stubs and WebSocket info"},
    ],
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # For production, restrict this to known frontends.
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def on_startup():
    """Initialize database connections and indexes on startup."""
    settings = get_settings()
    await connect_to_mongo(settings)
    logger.info("MongoDB connection established.")


@app.on_event("shutdown")
async def on_shutdown():
    """Close database connections on shutdown."""
    await close_mongo_connection()
    logger.info("MongoDB connection closed.")


# Routers
api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(prescriptions.router, prefix="/prescriptions", tags=["prescriptions"])
api_router.include_router(solana.router, prefix="/solana", tags=["solana"])
api_router.include_router(notifications.router, prefix="/notifications", tags=["notifications"])
app.include_router(api_router)


@app.get("/", tags=["health"], summary="Health Check", operation_id="health_check")
def health_check():
    """
    Health check endpoint.

    Returns:
        JSONResponse: Simple service healthy message.
    """
    return JSONResponse({"message": "Healthy"})


# PUBLIC_INTERFACE
@app.get(
    "/docs/websocket",
    tags=["notifications"],
    summary="WebSocket Usage",
    operation_id="notifications_websocket_usage",
)
def websocket_usage():
    """
    Provides instructions for connecting to the WebSocket notifications channel.

    Returns:
        JSON payload with connection details and usage notes.
    """
    return {
        "websocket_endpoint": "/notifications/ws",
        "notes": (
            "Connect with a JWT Bearer token query parameter '?token=YOUR_JWT'. "
            "Messages will be pushed when prescription statuses change."
        ),
        "example": "ws://localhost:3001/notifications/ws?token=eyJ...jwt",
    }
