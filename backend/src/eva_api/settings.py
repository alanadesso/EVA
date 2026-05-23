"""Typed application settings.

Pydantic-first config (CLAUDE.md): all environment/config crossing a boundary is a typed
model. Reads the repo-root ``.env`` — note ``env_file`` is resolved relative to the
process CWD, which for ``uv run`` is ``backend/``, hence ``../.env``. Most integration
keys are optional because the ``.env`` template intentionally ships with blanks until a
given integration is wired up (``extra="ignore"`` so unknown keys don't fail validation).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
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
    # Ticketmaster Discovery authenticates with the *Consumer Key* as `apikey`
    # (the Consumer Secret is only for the OAuth/Commerce APIs — unused here).
    # `ticketmaster_api_key` is kept as a legacy alias; `ticketmaster_key` resolves both.
    ticketmaster_consumer_key: str | None = None
    ticketmaster_consumer_secret: str | None = None
    ticketmaster_api_key: str | None = None
    eventfrog_api_key: str | None = None
    bandsintown_app_id: str | None = None
    songkick_api_key: str | None = None
    predicthq_token: str | None = None
    # Eventbrite is organization-scoped (authorized-only — the legacy public event search
    # was deprecated in 2020). Both values must be set to activate the adapter.
    eventbrite_oauth_token: str | None = None
    eventbrite_organization_id: str | None = None

    # --- Persistence: which backend serves the event index ---------------------------
    # The app serves events recently INGESTED into this store (scripts/ingest.py), not
    # live source calls per request. `store_backend` selects the backend:
    #   "sqlite"   — zero-setup open-source default; a local file (`sqlite_path`).
    #   "postgres" — open-source Postgres (e.g. the docker-compose postgis service) via
    #                `database_url`; disabled (None) when `database_url` is unset.
    #   "supabase" — the hosted Supabase path; disabled when SUPABASE_* are unset.
    #   "none"     — no store; /shortlist falls back to the live/seed path.
    # When the selected store is unavailable the layer is disabled and /shortlist degrades
    # gracefully to live/seed.
    store_backend: Literal["sqlite", "postgres", "supabase", "none"] = "sqlite"

    # SQLite file path (relative to the backend CWD), used when store_backend="sqlite".
    sqlite_path: str = "eva.db"

    # Postgres connection URL, used when store_backend="postgres" (e.g.
    # postgresql+psycopg://user:pass@localhost:5432/eva). None disables the postgres store.
    database_url: str | None = None

    # --- Persistence: Supabase (an optional hosted store, kept for later) -------------
    # Active only when store_backend="supabase". `supabase_key` may be the service-role
    # key (for the ingest writer) or the anon key for the read path; the PoC accepts
    # either. Events table SQL: backend/supabase/schema.sql.
    supabase_url: str | None = None
    supabase_key: str | None = None

    # --- Venue registry / geocoding ---
    # `google_maps_api_key` is the production/billed key; `google_maps_demo_key` is an
    # optional throwaway/demo key (handy for local development without billing exposure).
    # Consumers should read the unified `google_maps_key` property so either source works.
    google_maps_api_key: str | None = None
    google_maps_demo_key: str | None = None

    # --- Research: Reddit (official API, registered app — never feed scraping) ---
    reddit_client_id: str | None = None
    reddit_client_secret: str | None = None
    reddit_user_agent: str | None = None

    # --- Research: web search provider (Tavily) ---
    tavily_api_key: str | None = None

    # --- Scraping: Apify (renders JS-heavy event sites / Google Maps via actors) ---
    # FREE plan has limited monthly credits, so Apify-backed fetching is OFF by default
    # and meant for on-demand/batch ingestion (scripts/ingest_research.py), not every request.
    apify_default_key: str | None = None
    apify_research_enabled: bool = False

    # --- Web-research ingestion (LLM extraction over public pages; needs only ai-hub) ---
    # When on, the research adapter scrapes a curated list of public Lugano program pages
    # and extracts events via the LLM. Cached aggressively (LLM calls are slow/costly).
    research_scraping_enabled: bool = True

    # --- Geocoding: open-source Nominatim/OSM (no key; needs a descriptive UA) ---
    # An OSS alternative to Google Maps for the PoC. Respect the OSM usage policy
    # (<=1 req/s, identify yourself with a real contact URL). Same UA is also sent on
    # Overpass POSTs (research/osm.py) — see Wikimedia note above for why a bare
    # project name is not enough; OSM/Overpass operators block UAs without contact.
    nominatim_user_agent: str = (
        "eva-poc/0.1 (https://github.com/alanadesso/EVA; lugano event aggregator)"
    )
    nominatim_base_url: str = "https://nominatim.openstreetmap.org"

    # --- Observability & analytics (all guarded: no-op when unset) ---
    sentry_dsn: str | None = None
    sentry_traces_sample_rate: float = 0.1
    posthog_api_key: str | None = None
    posthog_host: str = "https://eu.i.posthog.com"

    # --- Geo prefilter defaults: Lugano + radius (CLAUDE.md: prefilter, then aggregate) ---
    default_latitude: float = 46.0037
    default_longitude: float = 8.9511
    default_radius_km: int = 25

    # --- Multi-city ---
    # Default city id used by ingest/shortlist when not overridden. Presets in
    # ``eva_api/data/cities.py`` (mirrored in ``frontend/src/lib/cities.ts``).
    default_city: str = "lugano"

    # --- Free image APIs for AI place cards (Wikimedia is keyless) ---
    # Wikimedia Commons requires a descriptive User-Agent that includes a contact URL
    # or email per its UA policy (https://meta.wikimedia.org/wiki/User-Agent_policy);
    # generic UAs without contact info are rate-limited or 403'd. Override via env if
    # forking — keep a real contact in the string so Wikimedia ops can reach you.
    wikimedia_user_agent: str = (
        "eva-poc/0.1 (https://github.com/alanadesso/EVA; lugano event aggregator)"
    )
    # Optional Unsplash fallback. Leave blank to disable.
    unsplash_access_key: str | None = None

    # --- Semantic re-rank (LLM via ai-hub) ---
    semantic_rerank_enabled: bool = True

    # Sanitise optional credentials. Two classes of `.env` garbage we have to defend
    # against, because pydantic-settings (python-dotenv) does NOT clean either:
    #
    # 1) `EVENTFROG_API_KEY= ` (trailing space from a copy-paste) — resolves to a
    #    truthy " ", slips past the `if settings.eventfrog_api_key:` adapter guard, and
    #    breaks the Bearer header with a cryptic 401. Strip whitespace + treat blank.
    # 2) `EVENTBRITE_OAUTH_TOKEN=    # private OAuth token of the connected organizer`
    #    — python-dotenv does NOT treat the `# ...` tail as a comment for unquoted
    #    values, so the WHOLE comment text becomes the value. Same 401 outcome from a
    #    bogus Bearer header. Any value starting with `#` is treated as unset.
    @field_validator(
        "aihub_api_key",
        "ticketmaster_consumer_key",
        "ticketmaster_consumer_secret",
        "ticketmaster_api_key",
        "eventfrog_api_key",
        "bandsintown_app_id",
        "songkick_api_key",
        "predicthq_token",
        "eventbrite_oauth_token",
        "eventbrite_organization_id",
        "database_url",
        "supabase_url",
        "supabase_key",
        "google_maps_api_key",
        "google_maps_demo_key",
        "reddit_client_id",
        "reddit_client_secret",
        "reddit_user_agent",
        "tavily_api_key",
        "apify_default_key",
        "sentry_dsn",
        "posthog_api_key",
        "unsplash_access_key",
        mode="before",
    )
    @classmethod
    def _blank_optional_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped or stripped.startswith("#"):
                # Blank, or an unquoted `.env` line whose value is actually just the
                # inline comment text (python-dotenv doesn't strip those). Either way,
                # treat as unset — better to disable an adapter than ship a bad header.
                return None
            return stripped
        return value

    @property
    def supabase_enabled(self) -> bool:
        """True when both Supabase credentials are set, so the persistence store can be
        used. When False, callers must degrade gracefully to the live/seed path."""
        return bool(self.supabase_url and self.supabase_key)

    @property
    def ticketmaster_key(self) -> str | None:
        """The value to send as the Discovery ``apikey`` — the Consumer Key, preferred,
        falling back to the legacy ``TICKETMASTER_API_KEY`` if that's all that's set."""
        return self.ticketmaster_consumer_key or self.ticketmaster_api_key

    @property
    def google_maps_key(self) -> str | None:
        """The Google Maps key to use at runtime — production key preferred, demo key as
        fallback. Returns ``None`` only when neither is set."""
        return self.google_maps_api_key or self.google_maps_demo_key


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor; use as a FastAPI dependency."""
    return Settings()
