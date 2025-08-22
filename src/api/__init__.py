"""
API package initializer.

Exports:
    app: FastAPI application instance from src.api.main
"""
from .main import app  # re-export for convenience
