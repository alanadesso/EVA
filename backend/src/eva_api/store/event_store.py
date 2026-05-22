"""Repository over the Supabase ``events`` table — the served event index.

This is the store the app reads from instead of hitting source adapters per request
(CLAUDE.md pipeline: aggregate -> store -> serve). An ingest job (scripts/ingest.py)
writes canonical :class:`~eva_api.models.Event` records here; ``/shortlist`` reads the
active ones back.

Two canonical invariants are preserved across the serialize/deserialize boundary:

* **Never invent an event / source-link everything** — a row is only deserialized back
  into an ``Event`` if it carries at least one source; ``Event`` validation rejects a
  sourceless row, so a malformed row cannot surface as an event.
* **Times in UTC** — written and read as ISO-8601 / timestamptz.

All Supabase access is guarded. The client is only constructed when both credentials are
set; :func:`get_event_store` returns ``None`` otherwise so callers fall back to the
existing live/seed behaviour. Network / parse failures raise :class:`StoreError`, which
the caller catches to fall back rather than failing the request.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from eva_api.models import Event
from eva_api.settings import Settings

if TYPE_CHECKING:
    from supabase import Client

logger = logging.getLogger(__name__)

_TABLE = "events"


class StoreError(RuntimeError):
    """A persistence-store operation failed (network, auth, or parse).

    Raised by :class:`EventStore` so the caller can decide to degrade gracefully (fall
    back to the live/seed path) instead of failing the request.
    """


def _event_to_row(event: Event) -> dict[str, Any]:
    """Serialize a canonical ``Event`` into a Supabase row.

    Uses Pydantic JSON-mode dumping so nested models (venue, sources) and special types
    (UUID, datetime, HttpUrl, enums) become JSON-safe primitives that map onto the table's
    scalar + JSONB columns.
    """
    payload = event.model_dump(mode="json")
    return {
        "id": payload["id"],
        "title": payload["title"],
        "description": payload["description"],
        "category": payload["category"],
        "starts_at": payload["starts_at"],
        "ends_at": payload["ends_at"],
        "status": payload["status"],
        "image_url": payload["image_url"],
        "image_is_ai_generated": payload["image_is_ai_generated"],
        "venue": payload["venue"],
        "sources": payload["sources"],
    }


def _row_to_event(row: dict[str, Any]) -> Event:
    """Deserialize a Supabase row back into a canonical ``Event``.

    Validation re-runs here, so the >=1-source invariant and UTC normalization are
    re-enforced on read; a bad row raises (caught and surfaced as ``StoreError``).
    """
    return Event.model_validate(
        {
            "id": row["id"],
            "title": row["title"],
            "description": row.get("description"),
            "category": row["category"],
            "starts_at": row["starts_at"],
            "ends_at": row.get("ends_at"),
            "status": row.get("status", "scheduled"),
            "image_url": row.get("image_url"),
            "image_is_ai_generated": row.get("image_is_ai_generated", False),
            "venue": row["venue"],
            "sources": row["sources"],
        }
    )


class EventStore:
    """Read/write the canonical events in the Supabase ``events`` table."""

    def __init__(self, client: Client) -> None:
        """Wrap an already-constructed Supabase client.

        Prefer :func:`get_event_store`, which constructs the client from settings and
        returns ``None`` when Supabase is unconfigured.
        """
        self._client = client

    def upsert_events(self, events: list[Event]) -> int:
        """Upsert events into the store (on ``id``); return the number written.

        Idempotent: re-ingesting the same canonical event overwrites its row rather than
        duplicating it (``id`` is the dedup key). Returns 0 for an empty input.
        """
        if not events:
            return 0
        rows = [_event_to_row(event) for event in events]
        try:
            self._client.table(_TABLE).upsert(rows, on_conflict="id").execute()
        except Exception as exc:  # noqa: BLE001 — normalize any client/network error.
            logger.exception("event store: upsert failed")
            raise StoreError(f"upsert failed: {exc}") from exc
        logger.info("event store: upserted %d event(s)", len(rows))
        return len(rows)

    def list_active_events(self) -> list[Event]:
        """Return the active-index events: those whose end (or start) is now-or-later.

        Mirrors ``Event.is_active`` (resolved against UTC now): a row is active when its
        ``ends_at`` is in the future, or — when there is no end — its ``starts_at`` is.
        """
        now_iso = datetime.now(UTC).isoformat()
        try:
            # ends_at >= now  OR  (ends_at is null AND starts_at >= now)
            response = (
                self._client.table(_TABLE)
                .select("*")
                .or_(f"ends_at.gte.{now_iso},and(ends_at.is.null,starts_at.gte.{now_iso})")
                .order("starts_at")
                .execute()
            )
        except Exception as exc:  # noqa: BLE001 — normalize any client/network error.
            logger.exception("event store: list_active_events query failed")
            raise StoreError(f"list_active_events failed: {exc}") from exc

        rows: list[Any] = response.data or []
        events: list[Event] = []
        for row in rows:
            try:
                events.append(_row_to_event(row))
            except Exception as exc:  # noqa: BLE001 — one bad row must not lose the rest.
                logger.warning("event store: skipping unparseable row %s: %s", row.get("id"), exc)
        logger.info("event store: %d active event(s) read", len(events))
        return events


# Explicit alias making the backend-specific name available alongside the historical
# ``EventStore`` name (kept for back-compat with existing imports/tests).
SupabaseEventStore = EventStore


def get_event_store(settings: Settings) -> EventStore | None:
    """Construct a Supabase :class:`EventStore` from settings, or ``None`` when unconfigured.

    Returning ``None`` (rather than raising) lets the caller fall back to the live/seed
    path when Supabase keys are not set — the graceful-degradation contract. The
    backend-dispatching factory lives in :mod:`eva_api.store` and delegates here for the
    ``store_backend="supabase"`` case.
    """
    if not settings.supabase_enabled:
        return None
    # Imported lazily so the rest of the app (and the test suite) runs without supabase
    # installed/configured.
    from supabase import create_client

    assert settings.supabase_url is not None  # narrowed by supabase_enabled
    assert settings.supabase_key is not None
    try:
        client = create_client(settings.supabase_url, settings.supabase_key)
    except Exception as exc:  # noqa: BLE001 — bad URL/key shouldn't crash the app.
        logger.exception("event store: client construction failed")
        raise StoreError(f"client construction failed: {exc}") from exc
    return EventStore(client)
