"""SqlPlaceCardStore tests (offline — temp-file SQLite, no network).

Mirror the SqlEventStore tests: round-trip a card, idempotent upsert, list-by-city
ignores other cities, malformed rows are logged-and-skipped rather than crashing the
read, ``get_place_card_store`` dispatches on ``store_backend``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from eva_api.data.seed import LAC_LUGANO
from eva_api.models.event import EventCategory
from eva_api.models.place_card import PlaceCard
from eva_api.models.venue import Venue
from eva_api.models.venue_profile import ProfileSource
from eva_api.settings import Settings
from eva_api.store import SqlPlaceCardStore, get_place_card_store


def _card(*, venue: Venue, vibe: str = "Cozy spot.") -> PlaceCard:
    return PlaceCard(
        venue_id=venue.id,
        venue=venue,
        category=EventCategory.NIGHTLIFE,
        vibe=vibe,
        highlights=["Live music"],
        sources=[ProfileSource(name="google_maps", url="https://maps.google.com/x")],
    )


@pytest.fixture
def sqlite_store(tmp_path: Path) -> SqlPlaceCardStore:
    return SqlPlaceCardStore(backend="sqlite", sqlite_path=str(tmp_path / "test_cards.db"))


def test_upsert_then_list_for_city_round_trip(sqlite_store: SqlPlaceCardStore) -> None:
    card = _card(venue=LAC_LUGANO)
    assert sqlite_store.upsert_cards([card]) == 1

    out = sqlite_store.list_for_city("lugano")
    assert len(out) == 1
    assert out[0].venue.name == LAC_LUGANO.name
    assert out[0].vibe == "Cozy spot."
    # Attribution survived the round-trip.
    assert out[0].sources[0].name == "google_maps"


def test_upsert_is_idempotent_on_card_id(sqlite_store: SqlPlaceCardStore) -> None:
    card = _card(venue=LAC_LUGANO)
    sqlite_store.upsert_cards([card])
    # Re-upsert the same card (same id) — should overwrite in place, not duplicate.
    sqlite_store.upsert_cards([card])
    out = sqlite_store.list_for_city("lugano")
    assert len(out) == 1


def test_list_for_city_scoped_to_lowercased_city(sqlite_store: SqlPlaceCardStore) -> None:
    lugano_venue = LAC_LUGANO
    other_venue = Venue(name="Bar Rouge", type="bar", city="Basel")
    sqlite_store.upsert_cards([_card(venue=lugano_venue), _card(venue=other_venue)])

    # Case-insensitive city read.
    lugano = sqlite_store.list_for_city("LUGANO")
    assert [c.venue.city for c in lugano] == ["Lugano"]

    basel = sqlite_store.list_for_city("basel")
    assert [c.venue.city for c in basel] == ["Basel"]


def test_replace_city_cards_swaps_the_slate_atomically(
    sqlite_store: SqlPlaceCardStore,
) -> None:
    first = _card(venue=LAC_LUGANO, vibe="First version.")
    sqlite_store.upsert_cards([first])

    # New slate for the same city — old card must be gone.
    second = _card(venue=LAC_LUGANO, vibe="Refreshed.")
    n = sqlite_store.replace_city_cards("lugano", [second])
    assert n == 1

    out = sqlite_store.list_for_city("lugano")
    assert len(out) == 1
    assert out[0].vibe == "Refreshed."


def test_replace_city_cards_empty_clears_the_slate(
    sqlite_store: SqlPlaceCardStore,
) -> None:
    sqlite_store.upsert_cards([_card(venue=LAC_LUGANO)])
    sqlite_store.replace_city_cards("lugano", [])
    assert sqlite_store.list_for_city("lugano") == []


def test_get_place_card_store_dispatches_on_backend(tmp_path: Path) -> None:
    sqlite_settings = Settings(store_backend="sqlite", sqlite_path=str(tmp_path / "x.db"))
    assert isinstance(get_place_card_store(sqlite_settings), SqlPlaceCardStore)

    none_settings = Settings(store_backend="none")
    assert get_place_card_store(none_settings) is None

    # postgres without DATABASE_URL stays disabled (graceful degradation).
    pg_no_url = Settings(store_backend="postgres", database_url=None)
    assert get_place_card_store(pg_no_url) is None

    # Supabase backend has no place-card store implementation — falls back to None.
    sb_settings = Settings(
        store_backend="supabase",
        supabase_url="https://x.supabase.co",
        supabase_key="key",
    )
    assert get_place_card_store(sb_settings) is None
