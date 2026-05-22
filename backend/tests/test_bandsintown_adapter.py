"""Bandsintown adapter tests (offline, respx-mocked).

Bandsintown's public API is artist-scoped (no city-wide geo endpoint), so the geo
``fetch()`` is a documented no-op; the real entrypoint exercised here is
``fetch_artist()``.
"""

from __future__ import annotations

import httpx
import pytest
import respx

from eva_api.adapters.bandsintown import BandsintownAdapter
from eva_api.models import EventCategory, EventStatus

_ENDPOINT = "https://rest.bandsintown.com/artists/Some%20Artist/events"

# Recorded-looking payload: a normal show, a sold-out show, a title-less show (falls back
# to lineup headliner), plus one record missing its url (must be skipped).
_FIXTURE = [
    {
        "id": "bit-1",
        "title": "Some Artist Live in Lugano",
        "datetime": "2099-09-01T20:00:00",
        "url": "https://www.bandsintown.com/e/bit-1",
        "venue": {
            "name": "Studio Foce",
            "city": "Lugano",
            "country": "Switzerland",
            "latitude": "46.0037",
            "longitude": "8.9511",
        },
        "lineup": ["Some Artist"],
        "offers": [{"type": "Tickets", "status": "available"}],
    },
    {
        "id": "bit-2",
        "title": "Sold Out Night",
        "datetime": "2099-10-01T21:00:00",
        "url": "https://www.bandsintown.com/e/bit-2",
        "venue": {"name": "Club Z", "city": "Lugano"},
        "lineup": ["Some Artist"],
        "offers": [{"type": "Tickets", "status": "sold out"}],
    },
    {
        "id": "bit-3",
        # no title -> falls back to lineup headliner; no venue coords.
        "datetime": "2099-11-01T19:30:00",
        "url": "https://www.bandsintown.com/e/bit-3",
        "venue": {"name": "Open Air"},
        "lineup": ["Some Artist", "Support Act"],
    },
    {
        "id": "bit-4",
        "title": "No Link Show",
        "datetime": "2099-12-01T20:00:00",
        "venue": {"name": "Nowhere"},
    },
]


@respx.mock
@pytest.mark.anyio
async def test_bandsintown_fetch_artist_normalizes_events() -> None:
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=_FIXTURE))

    adapter = BandsintownAdapter(app_id="test-app")
    events = await adapter.fetch_artist("Some Artist")

    # The url-less record is skipped.
    assert len(events) == 3
    by_title = {e.title: e for e in events}

    live = by_title["Some Artist Live in Lugano"]
    assert live.category is EventCategory.MUSIC
    assert live.status is EventStatus.SCHEDULED
    assert live.venue.name == "Studio Foce"
    assert live.venue.city == "Lugano"
    assert live.venue.latitude == pytest.approx(46.0037)
    assert live.sources[0].name == "bandsintown"
    assert str(live.sources[0].url) == "https://www.bandsintown.com/e/bit-1"

    assert by_title["Sold Out Night"].status is EventStatus.SOLD_OUT

    # Title-less record fell back to the lineup headliner (a real fact, not invented).
    headliner = by_title["Some Artist"]
    assert headliner.venue.latitude is None


@respx.mock
@pytest.mark.anyio
async def test_bandsintown_geo_fetch_is_noop() -> None:
    # No HTTP call should be made; a city-wide geo query returns [] (never a fabricated feed).
    adapter = BandsintownAdapter(app_id="test-app")
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)
    assert events == []
