"""Application configuration.

All runtime configuration is read from environment variables (and, for local
development, a `.env` file). Nothing here should ever contain a real secret --
see `.env.example` for the documented list of variables an operator must set.
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings, populated from the environment.

    Fields reserved for later phases (WhatsApp, vision AI) are declared now so
    the full configuration surface is visible in one place, even though
    nothing consumes them until those phases land.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Core app ---
    app_name: str = "cnc-shop-copilot"
    app_env: str = "development"
    debug: bool = False
    log_level: str = "INFO"

    # --- Database ---
    database_url: str = Field(
        ...,
        description="SQLAlchemy connection string, e.g. postgresql+psycopg://user:pass@host:5432/db",
    )

    # --- Security ---
    secret_key: str = Field(..., description="Used for signing tokens/sessions.")
    internal_api_key: str = Field(
        ...,
        description=(
            "Shared secret n8n sends as X-API-Key on every request. This backend has no "
            "end-user login -- WhatsApp/n8n is the only client, and this key proves a "
            "request actually came from it."
        ),
    )

    # --- CORS ---
    cors_origins: str = Field(
        default="http://localhost:3000",
        description="Comma-separated list of allowed origins.",
    )

    # --- Phase 5: WhatsApp Cloud API (unused until Phase 5) ---
    whatsapp_cloud_api_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = ""

    # --- Phase 6: Vision AI provider (unused until Phase 6) ---
    vision_api_provider: str = ""
    vision_api_key: str = ""

    @property
    def cors_origins_list(self) -> list[str]:
        """CORS origins as a clean list, splitting the comma-separated env value."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance.

    Cached so the environment is only parsed once per process; tests can
    override this via FastAPI's dependency_overrides on `get_settings`.
    """
    return Settings()
