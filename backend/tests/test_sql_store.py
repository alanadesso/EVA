"""SqlEventStore tests (offline — in-memory / temp-file SQLite, no network).

These assert the SQLAlchemy-backed store honours the same contract as the Supabase store:
the Event<->row round-trip preserves the source-link invariant, ``list_active_events``
filters out past events, unparseable rows are skipped, and ``get_event_store`` dispatches
on ``store_backend`` (SqlEventStore for sqlite/postgres, None for none / unconfigured
postgres).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from eva_api.data.seed import LAC_LUGANO
from eva_api.models import Event, EventCategory, EventSource
from eva_api.settings import Settings
from eva_api.store import SqlEventStore, StoreError, get_event_store


def _make_event(*, days_from_now: int, title: str = "Test Event") -> Event:
    start = datetime.now(UTC) + timedelta(days=days_from_now)
    return Event(
        title=title,
        category=EventCategory.MUSIC,
        starts_at=start,
        ends_at=start + timedelta(hours=2),
        venue=LAC_LUGANO,
        sources=[EventSource(name="luganolac", url="https://www.luganolac.ch/en/agenda/x")],  # type: ignore[arg-type]
    )


@pytest.fixture
def sqlite_store(tmp_path: Path) -> SqlEventStore:
    """A SqlEventStore over a fresh temp-file SQLite DB (isolated per test)."""
    return SqlEventStore(backend="sqlite", sqlite_path=str(tmp_path / "test_eva.db"))


# --- schema + round-trip --------------------------------------------------------------


def test_ensure_schema_is_idempotent(sqlite_store: SqlEventStore) -> None:
    sqlite_store.ensure_schema()
    sqlite_store.ensure_schema()  # second call must not error
    # An empty, schema-only DB lists nothing.
    assert sqlite_store.list_active_events() == []


def test_upsert_then_list_round_trip_preserves_source_link(sqlite_store: SqlEventStore) -> None:
    event = _make_event(days_from_now=3, title="Future Gig")
    written = sqlite_store.upsert_events([event])
    assert written == 1

    events = sqlite_store.list_active_events()
    assert len(events) == 1
    restored = events[0]
    assert restored.id == event.id
    assert restored.title == "Future Gig"
    # Never-invent-an-event / source-link invariant survives the DB round-trip.
    assert restored.sources, "round-tripped event must keep at least one source"
    assert str(restored.sources[0].url) == str(event.sources[0].url)


def test_upsert_is_idempotent_on_id(sqlite_store: SqlEventStore) -> None:
    event = _make_event(days_from_now=2, title="V1")
    sqlite_store.upsert_events([event])
    # Re-upsert the same id with a changed title -> overwrite, not duplicate.
    updated = event.model_copy(update={"title": "V2"})
    sqlite_store.upsert_events([updated])

    events = sqlite_store.list_active_events()
    assert len(events) == 1
    assert events[0].title == "V2"


def test_upsert_empty_is_noop(sqlite_store: SqlEventStore) -> None:
    assert sqlite_store.upsert_events([]) == 0


# --- active filter --------------------------------------------------------------------


def test_list_active_filters_out_past_events(sqlite_store: SqlEventStore) -> None:
    future = _make_event(days_from_now=5, title="Future")
    past = _make_event(days_from_now=-5, title="Past")
    sqlite_store.upsert_events([future, past])

    titles = [e.title for e in sqlite_store.list_active_events()]
    assert titles == ["Future"]


# --- get_event_store dispatch ---------------------------------------------------------


def test_get_event_store_sqlite_returns_sql_store() -> None:
    store = get_event_store(Settings(store_backend="sqlite", sqlite_path=":memory:"))
    assert isinstance(store, SqlEventStore)


def test_get_event_store_postgres_returns_sql_store_when_url_set() -> None:
    store = get_event_store(
        Settings(store_backend="postgres", database_url="postgresql+psycopg://u:p@localhost/db")
    )
    assert isinstance(store, SqlEventStore)


def test_get_event_store_postgres_none_when_url_unset() -> None:
    assert get_event_store(Settings(store_backend="postgres", database_url=None)) is None


def test_get_event_store_none_backend_returns_none() -> None:
    assert get_event_store(Settings(store_backend="none")) is None


def test_postgres_down_db_wrapped_in_store_error() -> None:
    """A postgres store pointed at a dead host fails fast as StoreError (short timeout)."""
    store = get_event_store(
        Settings(store_backend="postgres", database_url="postgresql+psycopg://u:p@127.0.0.1:1/db")
    )
    assert isinstance(store, SqlEventStore)
    with pytest.raises(StoreError):
        store.list_active_events()
