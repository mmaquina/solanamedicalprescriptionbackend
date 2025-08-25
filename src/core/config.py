"""
Application configuration module.

Uses Pydantic BaseSettings (via pydantic-settings) to load configuration from:
- Environment variables (highest precedence)
- .env file in project root (if present)

IMPORTANT:
- For MongoDB settings there are NO FALLBACK DEFAULTS. The environment variables
  MONGODB_URL and MONGODB_DB are REQUIRED and must be set in your environment or .env file.
  If they are missing or empty, the application will fail to start.

Other notes:
- Optional variables have defaults documented below.
- Avoid hardcoding configuration; always prefer environment variables.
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

    # Database (REQUIRED: no defaults)
    # No default value: MUST be supplied via environment (.env) using the aliases below.
    mongodb_url: str = Field(
        ...,
        validation_alias="MONGODB_URL",
        description="MongoDB connection string/URI. REQUIRED. No default; must be provided via environment (.env).",
    )
    mongodb_db: str = Field(
        ...,
        validation_alias="MONGODB_DB",
        description="MongoDB database name. REQUIRED. No default; must be provided via environment (.env).",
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
    solana_payer_private_key: str = Field(
        default="",
        validation_alias="SOLANA_PAYER_PRIVATE_KEY",
        description=(
            "Base58-encoded 64-byte ed25519 secret key (or JSON array of ints) for the payer used "
            "to sign Memo transactions. REQUIRED to anchor prescription hashes on-chain."
        ),
    )

    # CORS
    allow_origins: str = Field(default="*", validation_alias="ALLOW_ORIGINS", description="CORS allow origins")

    # pydantic-settings config
    model_config = SettingsConfigDict(
        env_file=".env",  # load variables from .env if present
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        env_ignore_empty=True,  # ignore empty env vars to avoid accidental empty strings
    )


# PUBLIC_INTERFACE
@lru_cache
def get_settings() -> Settings:
    """
    Return cached application settings.

    This function caches the Settings instance to avoid re-parsing environment variables
    on every access.

    Behavior:
        - Will raise a pydantic ValidationError if required MongoDB environment variables
          (MONGODB_URL, MONGODB_DB) are not provided.
        - Optionally reads ENVIRONMENT to set the 'environment' field.
    """
    # For convenience, allow ENVIRONMENT to set the 'environment' field if provided.
    # pydantic-settings already maps env -> fields via aliases, but we explicitly read ENVIRONMENT too.
    environment = os.getenv("ENVIRONMENT")
    s = Settings()
    if environment:
        s.environment = environment
    return s
