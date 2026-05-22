"""Typed application settings.

Pydantic-first config (CLAUDE.md): all environment/config crossing a boundary is a typed
model. Reads the repo-root ``.env`` — note ``env_file`` is resolved relative to the
process CWD, which for ``uv run`` is ``backend/``, hence ``../.env``. Most integration
keys are optional because the ``.env`` template intentionally ships with blanks until a
given integration is wired up (``extra="ignore"`` so unknown keys don't fail validation).
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- App ---
    environment: str = "development"
    log_level: str = "info"

    # --- Frontend origin allowed by CORS (static export calls cross-origin) ---
    frontend_origin: str = "http://localhost:3000"

    # --- LLM: Adesso AI Hub (all LLM calls route through the ai-hub layer) ---
    aihub_api_key: str | None = None
    aihub_base_url: str = "https://adesso-ai-hub.3asabc.de/v1"
    aihub_model: str = "gpt-oss-120b-sovereign"

    # --- Aggregation source APIs ---
    ticketmaster_api_key: str | None = None

    # --- Venue registry / geocoding ---
    google_maps_api_key: str | None = None

    # --- Research: Reddit (official API, registered app — never feed scraping) ---
    reddit_client_id: str | None = None
    reddit_client_secret: str | None = None
    reddit_user_agent: str | None = None

    # --- Geo prefilter defaults: Lugano + radius (CLAUDE.md: prefilter, then aggregate) ---
    default_latitude: float = 46.0037
    default_longitude: float = 8.9511
    default_radius_km: int = 25


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor; use as a FastAPI dependency."""
    return Settings()
