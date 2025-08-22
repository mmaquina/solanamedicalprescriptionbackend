"""
Application configuration module.

Uses Pydantic BaseSettings (via pydantic-settings) to load configuration from:
- Environment variables (highest precedence)
- .env file in project root (if present)
- Default values (lowest precedence)

Required database variables:
- MONGODB_URL: MongoDB connection string/URI
- MONGODB_DB:  Default database name to use

Other optional variables:
- ENVIRONMENT
- JWT_SECRET, JWT_ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES
- SOLANA_RPC_URL
- ALLOW_ORIGINS
"""

import os
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # App
    app_name: str = Field(default="Solana Prescription Backend API", description="Application name")
    environment: str = Field(default="development", description="Environment name (development|staging|production)")

    # Database
    mongodb_url: str = Field(
        default="mongodb://localhost:27017",
        validation_alias="MONGODB_URL",
        description="MongoDB connection string/URI",
    )
    mongodb_db: str = Field(
        default="prescriptions_db",
        validation_alias="MONGODB_DB",
        description="MongoDB database name",
    )

    # Auth
    jwt_secret: str = Field(
        default="CHANGE_ME_IN_ENV",
        validation_alias="JWT_SECRET",
        description="Secret for signing JWT tokens",
    )
    jwt_algorithm: str = Field(default="HS256", validation_alias="JWT_ALGORITHM", description="JWT algorithm")
    access_token_expire_minutes: int = Field(
        default=60,
        validation_alias="ACCESS_TOKEN_EXPIRE_MINUTES",
        description="Access token expiration time in minutes",
    )

    # Solana
    solana_rpc_url: str = Field(
        default="https://api.devnet.solana.com",
        validation_alias="SOLANA_RPC_URL",
        description="Solana JSON-RPC URL",
    )

    # CORS
    allow_origins: str = Field(default="*", validation_alias="ALLOW_ORIGINS", description="CORS allow origins")

    # pydantic-settings config
    model_config = SettingsConfigDict(
        env_file=".env",  # load variables from .env if present
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        env_ignore_empty=True,  # ignore empty env vars to allow defaults
    )


# PUBLIC_INTERFACE
@lru_cache
def get_settings() -> Settings:
    """Return cached application settings.

    This function caches the Settings instance to avoid re-parsing environment variables
    on every access. It reads variables following the precedence described in this module docstring.
    """
    # For convenience, allow ENVIRONMENT to set the 'environment' field if provided.
    # pydantic-settings already maps env -> fields via aliases, but we explicitly read ENVIRONMENT too.
    environment = os.getenv("ENVIRONMENT")
    s = Settings()
    if environment:
        s.environment = environment
    return s
