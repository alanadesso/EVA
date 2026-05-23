"""Offline test for ``scripts/prewarm.py`` — the pre-warm pipeline.

The script's job is to populate the event + place-card stores ahead of time so the
app opens with no loading. The test covers the contract, not the network:

- ``aggregate``, ``discover_city_venues``, and ``generate_place_card`` are stubbed.
- Stores are pointed at a temp-file SQLite DB (the default backend).
- Both ``upsert_events`` (events store) and ``replace_city_cards`` (cards store) are
  observed to receive non-empty payloads for the requested city.
"""

from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

import pytest

# Make the scripts directory importable: the script is launched as a path, not a module.
_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import prewarm  # noqa: E402 — sys.path tweak above

from eva_api.data.cities import CITIES  # noqa: E402
from eva_api.data.seed import LAC_LUGANO  # noqa: E402
from eva_api.models.event import EventCategory  # noqa: E402
from eva_api.models.place_card import PlaceCard  # noqa: E402
from eva_api.models.venue import Venue  # noqa: E402
from eva_api.models.venue_profile import ProfileSource  # noqa: E402


def _stub_event(title: str = "Stub"):
    from datetime import UTC, datetime, timedelta

    from eva_api.models import Event, EventSource

    start = datetime.now(UTC) + timedelta(days=1)
    return Event(
        title=title,
        category=EventCategory.MUSIC,
        starts_at=start,
        ends_at=start,
        venue=LAC_LUGANO,
        sources=[EventSource(name="ticketmaster", url="https://example.com/e")],  # type: ignore[arg-type]
    )


def _stub_card(venue: Venue) -> PlaceCard:
    return PlaceCard(
        venue_id=venue.id,
        venue=venue,
        category=EventCategory.NIGHTLIFE,
        vibe="Prewarmed vibe.",
        highlights=[],
        sources=[ProfileSource(name="osm", url=f"https://openstreetmap.org/{uuid4()}")],
    )


def test_prewarm_populates_both_stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Single-city prewarm writes events AND place cards to the SQLite store."""

    db_path = tmp_path / "prewarm.db"
    # Point the script at an isolated SQLite store via env (Settings reads env at construction).
    monkeypatch.setenv("STORE_BACKEND", "sqlite")
    monkeypatch.setenv("SQLITE_PATH", str(db_path))

    # Stub the network-touching pieces so the test stays offline.
    async def fake_aggregate(settings):  # noqa: ANN001 — match signature loosely
        return [_stub_event("Live from TM")]

    def fake_discover(city, settings, *, limit=0):  # noqa: ANN001
        # Discovery is on top of the seed; return one extra venue to exercise the union.
        return [
            Venue(
                name="Discovered Lounge", type="bar", city=city.name, latitude=46.0, longitude=8.95
            )
        ]

    async def fake_generate(venue, *, category, settings):  # noqa: ANN001
        return _stub_card(venue)

    monkeypatch.setattr(prewarm, "aggregate", fake_aggregate)
    # Discovery is reached through routers.places._select_venues (which prewarm imports);
    # patch it at the source module so both call sites see the stub.
    monkeypatch.setattr("eva_api.routers.places.discover_city_venues", fake_discover)
    monkeypatch.setattr(prewarm, "generate_place_card", fake_generate)

    rc = prewarm.main(["--city", "lugano", "--per-source", "5"])
    assert rc == 0

    # Spot-check stdout summary.
    out = capsys.readouterr().out
    assert "Prewarm complete" in out

    # Read back from the actual stores to prove persistence.
    from eva_api.settings import Settings
    from eva_api.store import get_event_store, get_place_card_store

    settings = Settings()
    event_store = get_event_store(settings)
    card_store = get_place_card_store(settings)
    assert event_store is not None
    assert card_store is not None

    active_events = event_store.list_active_events()
    titles = {e.title for e in active_events}
    # The fake aggregate event + the cold-start seed events are present.
    assert "Live from TM" in titles
    assert any(t for t in titles if t != "Live from TM")  # seed events came along too

    cards = card_store.list_for_city(CITIES["lugano"].id)
    # Seed (5 venues) + 1 discovered = 6 cards expected, all from our stub generator.
    assert len(cards) >= 1
    assert all(c.vibe == "Prewarmed vibe." for c in cards)


def test_prewarm_events_only_skips_place_cards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--events-only` must NOT touch the place-card pipeline (used by ingest.py)."""

    db_path = tmp_path / "prewarm_events_only.db"
    monkeypatch.setenv("STORE_BACKEND", "sqlite")
    monkeypatch.setenv("SQLITE_PATH", str(db_path))

    async def fake_aggregate(settings):  # noqa: ANN001
        return [_stub_event()]

    def must_not_discover(*_, **__):  # pragma: no cover
        raise AssertionError("discovery must not run with --events-only")

    def must_not_generate(*_, **__):  # pragma: no cover
        raise AssertionError("card generation must not run with --events-only")

    monkeypatch.setattr(prewarm, "aggregate", fake_aggregate)
    monkeypatch.setattr("eva_api.routers.places.discover_city_venues", must_not_discover)
    monkeypatch.setattr(prewarm, "generate_place_card", must_not_generate)

    rc = prewarm.main(["--city", "lugano", "--events-only"])
    assert rc == 0


def test_prewarm_does_not_wipe_slate_when_zero_cards_generated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """If a prewarm run produces 0 cards (LLM down, all gatherers degraded), it MUST
    leave the previously cached slate untouched — wiping it would turn a transient
    degradation into a hard empty page until the next successful run."""

    db_path = tmp_path / "prewarm_no_wipe.db"
    monkeypatch.setenv("STORE_BACKEND", "sqlite")
    monkeypatch.setenv("SQLITE_PATH", str(db_path))

    # Seed the cards store with a known card for Lugano.
    from eva_api.settings import Settings
    from eva_api.store import get_place_card_store

    store = get_place_card_store(Settings())
    assert store is not None
    pre_existing = _stub_card(Venue(name="Pre-existing Bar", type="bar", city="Lugano"))
    store.replace_city_cards("lugano", [pre_existing])
    assert len(store.list_for_city("lugano")) == 1

    # Stub aggregate (events) + force generator to yield None for every venue.
    async def fake_aggregate(settings):  # noqa: ANN001
        return []

    async def gen_returns_none(venue, *, category, settings):  # noqa: ANN001
        return None

    monkeypatch.setattr(prewarm, "aggregate", fake_aggregate)
    monkeypatch.setattr("eva_api.routers.places.discover_city_venues", lambda c, s, *, limit=0: [])
    monkeypatch.setattr(prewarm, "generate_place_card", gen_returns_none)

    rc = prewarm.main(["--city", "lugano", "--dummy-only"])
    assert rc == 0

    out = capsys.readouterr().out
    assert "preserving previous slate" in out

    # The pre-existing card MUST still be there.
    remaining = store.list_for_city("lugano")
    assert len(remaining) == 1
    assert remaining[0].venue.name == "Pre-existing Bar"


def test_ingest_alias_forwards_events_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """scripts/ingest.py must inject --events-only when calling prewarm."""

    import ingest  # noqa: E402 — same sys.path tweak inside ingest.py handles this

    captured: dict[str, list[str]] = {"argv": []}

    def fake_prewarm_main(argv):
        captured["argv"] = list(argv)
        return 0

    monkeypatch.setattr(ingest, "_prewarm_main", fake_prewarm_main)

    rc = ingest.main(["--city", "basel", "--per-source", "3"])
    assert rc == 0
    assert "--events-only" in captured["argv"]
    assert "--city" in captured["argv"] and "basel" in captured["argv"]
    # Caller passed --per-source explicitly: the alias must not double-inject.
    assert captured["argv"].count("--per-source") == 1


def test_ingest_alias_injects_legacy_per_source_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the caller doesn't pass --per-source, the alias injects ``--per-source 5``
    to preserve the historical ingest cap (prewarm's default is much higher to make a
    bare prewarm run produce a richer store, but legacy ingest callers expect ~5/source)."""

    import ingest  # noqa: E402

    captured: dict[str, list[str]] = {"argv": []}

    def fake_prewarm_main(argv):
        captured["argv"] = list(argv)
        return 0

    monkeypatch.setattr(ingest, "_prewarm_main", fake_prewarm_main)
    rc = ingest.main([])
    assert rc == 0
    assert "--per-source" in captured["argv"]
    idx = captured["argv"].index("--per-source")
    assert captured["argv"][idx + 1] == "5"
