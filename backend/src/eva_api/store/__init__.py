"""Persistence store — the served event index (Supabase-backed).

The app serves events recently *ingested* into this store (scripts/ingest.py), rather than
calling source adapters on every request. All Supabase usage is guarded: when Supabase is
unconfigured the factory returns ``None`` and callers degrade gracefully to the live/seed
path (CLAUDE.md: graceful degradation, never break the endpoint).
"""

from eva_api.store.event_store import EventStore, StoreError, get_event_store

__all__ = ["EventStore", "StoreError", "get_event_store"]
