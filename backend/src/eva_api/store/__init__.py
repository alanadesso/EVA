"""Persistence store — the served event index.

The app serves events recently *ingested* into this store (scripts/ingest.py), rather than
calling source adapters on every request. The active backend is selected by
``Settings.store_backend``:

* ``"sqlite"`` (default) — an open-source local file via :class:`SqlEventStore`. Zero
  setup: the schema is created on first use.
* ``"postgres"`` — open-source Postgres via :class:`SqlEventStore` (needs ``database_url``;
  ``None`` when unset).
* ``"supabase"`` — the hosted :class:`SupabaseEventStore` (needs ``SUPABASE_*``; ``None``
  when unset).
* ``"none"`` — no store.

Every backend is guarded: when the selected store is unconfigured the factory returns
``None`` and callers degrade gracefully to the live/seed path (CLAUDE.md: graceful
degradation, never break the endpoint).
"""

from __future__ import annotations

import logging

from eva_api.settings import Settings
from eva_api.store.event_store import (
    EventStore,
    StoreError,
    SupabaseEventStore,
)
from eva_api.store.event_store import (
    get_event_store as _get_supabase_store,
)
from eva_api.store.place_card_store import (
    SqlPlaceCardStore,
    get_place_card_store,
)
from eva_api.store.sql_store import SqlEventStore

logger = logging.getLogger(__name__)

# A store exposes upsert_events + list_active_events; both backends satisfy that surface.
AnyEventStore = SqlEventStore | EventStore

__all__ = [
    "EventStore",
    "SqlEventStore",
    "SqlPlaceCardStore",
    "StoreError",
    "SupabaseEventStore",
    "get_event_store",
    "get_place_card_store",
]


def get_event_store(settings: Settings) -> AnyEventStore | None:
    """Build the store for the configured backend, or ``None`` when unconfigured.

    Dispatches on ``settings.store_backend``:

    * ``"sqlite"``   → :class:`SqlEventStore` over a local SQLite file.
    * ``"postgres"`` → :class:`SqlEventStore` over ``database_url`` (``None`` if unset).
    * ``"supabase"`` → :class:`SupabaseEventStore` if ``supabase_enabled`` else ``None``.
    * ``"none"``     → ``None``.

    Returning ``None`` (rather than raising) lets callers fall back to the live/seed path.
    """
    backend = settings.store_backend

    if backend == "sqlite":
        return SqlEventStore(backend="sqlite", sqlite_path=settings.sqlite_path)

    if backend == "postgres":
        if not settings.database_url:
            logger.info("store: store_backend=postgres but DATABASE_URL unset; store disabled")
            return None
        return SqlEventStore(backend="postgres", database_url=settings.database_url)

    if backend == "supabase":
        return _get_supabase_store(settings)

    return None
