"""EventStore + store-backed /shortlist tests (offline — the supabase client is mocked).

These never touch the network. They assert the Event<->row round-trip preserves the
source-link invariant, that ``list_active_events`` filters past events, that
``get_event_store`` is ``None`` when unconfigured, and that ``/shortlist`` prefers the
store when enabled+non-empty and falls back to the seed when the store is empty or errors.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eva_api.data.seed import LAC_LUGANO
from eva_api.models import Event, EventCategory, EventSource
from eva_api.settings import Settings, get_settings
from eva_api.store import event_store as event_store_module
from eva_api.store.event_store import (
    EventStore,
    StoreError,
    _event_to_row,
    _row_to_event,
    get_event_store,
)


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


# --- Fake supabase client ------------------------------------------------------------


class _FakeQuery:
    """Records calls and returns canned rows; mimics the chained builder surface used."""

    def __init__(self, rows: list[dict[str, Any]] | None = None, *, raise_on_execute: bool = False):
        self._rows = rows or []
        self._raise = raise_on_execute
        self.upserted: list[dict[str, Any]] | None = None

    def select(self, *_: Any) -> _FakeQuery:
        return self

    def or_(self, *_: Any) -> _FakeQuery:
        return self

    def order(self, *_: Any) -> _FakeQuery:
        return self

    def upsert(self, rows: list[dict[str, Any]], *, on_conflict: str | None = None) -> _FakeQuery:
        self.upserted = rows
        return self

    def execute(self) -> Any:
        if self._raise:
            raise RuntimeError("boom")
        return type("Resp", (), {"data": self._rows})()


class _FakeClient:
    def __init__(self, query: _FakeQuery):
        self._query = query

    def table(self, _name: str) -> _FakeQuery:
        return self._query


# --- serialize / deserialize round-trip ----------------------------------------------


def test_row_round_trip_preserves_source_link() -> None:
    event = _make_event(days_from_now=3)
    row = _event_to_row(event)

    # Row shape matches the table columns.
    assert row["id"] == str(event.id)
    assert row["title"] == event.title
    assert isinstance(row["venue"], dict)
    assert isinstance(row["sources"], list) and row["sources"]

    restored = _row_to_event(row)
    assert restored.id == event.id
    assert restored.title == event.title
    # Never-invent-an-event / source-link invariant survives the round-trip.
    assert restored.sources, "round-tripped event must keep at least one source"
    assert str(restored.sources[0].url) == str(event.sources[0].url)


def test_row_missing_sources_rejected() -> None:
    """A sourceless row must not deserialize into an Event (invariant enforced on read)."""
    row = _event_to_row(_make_event(days_from_now=3))
    row["sources"] = []
    with pytest.raises(Exception):  # noqa: B017 — pydantic ValidationError
        _row_to_event(row)


# --- list_active_events ---------------------------------------------------------------


def test_list_active_events_deserializes_rows() -> None:
    rows = [_event_to_row(_make_event(days_from_now=2, title="Future"))]
    store = EventStore(_FakeClient(_FakeQuery(rows)))  # type: ignore[arg-type]

    events = store.list_active_events()
    assert len(events) == 1
    assert events[0].title == "Future"
    assert events[0].is_active


def test_list_active_events_skips_unparseable_rows() -> None:
    good = _event_to_row(_make_event(days_from_now=2, title="Good"))
    bad = _event_to_row(_make_event(days_from_now=2, title="Bad"))
    bad["sources"] = []  # violates the >=1-source invariant -> skipped, not fatal
    store = EventStore(_FakeClient(_FakeQuery([good, bad])))  # type: ignore[arg-type]

    events = store.list_active_events()
    assert [e.title for e in events] == ["Good"]


def test_list_active_events_wraps_errors_in_store_error() -> None:
    store = EventStore(_FakeClient(_FakeQuery(raise_on_execute=True)))  # type: ignore[arg-type]
    with pytest.raises(StoreError):
        store.list_active_events()


# --- upsert ---------------------------------------------------------------------------


def test_upsert_events_writes_rows_and_counts() -> None:
    query = _FakeQuery()
    store = EventStore(_FakeClient(query))  # type: ignore[arg-type]

    written = store.upsert_events([_make_event(days_from_now=1), _make_event(days_from_now=2)])
    assert written == 2
    assert query.upserted is not None and len(query.upserted) == 2


def test_upsert_empty_is_noop() -> None:
    query = _FakeQuery()
    store = EventStore(_FakeClient(query))  # type: ignore[arg-type]
    assert store.upsert_events([]) == 0
    assert query.upserted is None


# --- get_event_store factory ----------------------------------------------------------


def test_get_event_store_none_when_unconfigured() -> None:
    settings = Settings(supabase_url=None, supabase_key=None)
    assert settings.supabase_enabled is False
    assert get_event_store(settings) is None


def test_get_event_store_builds_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(supabase_url="https://x.supabase.co", supabase_key="key")
    assert settings.supabase_enabled is True

    created: dict[str, Any] = {}

    def _fake_create(url: str, key: str) -> _FakeClient:
        created["url"] = url
        created["key"] = key
        return _FakeClient(_FakeQuery())

    # The factory imports create_client lazily from the supabase package.
    monkeypatch.setattr("supabase.create_client", _fake_create)
    store = get_event_store(settings)
    assert isinstance(store, EventStore)
    assert created == {"url": "https://x.supabase.co", "key": "key"}


# --- /shortlist store wiring ----------------------------------------------------------


@pytest.fixture
def enable_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """Flip the cached settings so the router takes the store branch."""
    settings = get_settings()
    monkeypatch.setattr(settings, "supabase_url", "https://x.supabase.co")
    monkeypatch.setattr(settings, "supabase_key", "key")


def test_shortlist_uses_store_when_non_empty(
    client: TestClient, enable_store: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = [_make_event(days_from_now=4, title="From Store")]

    class _Store:
        def list_active_events(self) -> list[Event]:
            return stored

    monkeypatch.setattr(
        "eva_api.routers.shortlist.get_event_store", lambda _settings: _Store()
    )

    response = client.get("/shortlist")
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "store"
    assert body["count"] == 1
    assert body["events"][0]["title"] == "From Store"
    # Source-link invariant holds on the served store path too.
    assert body["events"][0]["sources"][0]["url"]


def test_shortlist_falls_back_to_seed_when_store_empty(
    client: TestClient, enable_store: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _EmptyStore:
        def list_active_events(self) -> list[Event]:
            return []

    monkeypatch.setattr(
        "eva_api.routers.shortlist.get_event_store", lambda _settings: _EmptyStore()
    )
    # Ensure no live source is configured so the fallback resolves to seed.
    settings = get_settings()
    monkeypatch.setattr(settings, "ticketmaster_consumer_key", None)
    monkeypatch.setattr(settings, "ticketmaster_api_key", None)

    response = client.get("/shortlist")
    assert response.status_code == 200
    assert response.json()["source"] == "seed"


def test_shortlist_falls_back_to_seed_when_store_errors(
    client: TestClient, enable_store: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _BrokenStore:
        def list_active_events(self) -> list[Event]:
            raise StoreError("unreachable")

    monkeypatch.setattr(
        "eva_api.routers.shortlist.get_event_store", lambda _settings: _BrokenStore()
    )
    settings = get_settings()
    monkeypatch.setattr(settings, "ticketmaster_consumer_key", None)
    monkeypatch.setattr(settings, "ticketmaster_api_key", None)

    response = client.get("/shortlist")
    assert response.status_code == 200
    assert response.json()["source"] == "seed"


def test_event_store_module_table_constant() -> None:
    """Guard against a typo in the table name the SQL schema creates."""
    assert event_store_module._TABLE == "events"
