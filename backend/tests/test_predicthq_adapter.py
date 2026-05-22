"""PredictHQ adapter tests (offline, respx-mocked)."""

from __future__ import annotations

import httpx
import pytest
import respx

from eva_api.adapters.predicthq import PredictHQAdapter
from eva_api.models import EventCategory, EventStatus

_ENDPOINT = "https://api.predicthq.com/v1/events/"

# Recorded-looking payload: a concert, a sports event, a festival missing optional fields
# (no end, no geo), plus one unnormalizable record (no title) that must be skipped.
_FIXTURE = {
    "count": 4,
    "results": [
        {
            "id": "phq-concert-1",
            "title": "Open-Air Concert",
            "category": "concerts",
            "start": "2099-09-01T19:00:00Z",
            "end": "2099-09-01T23:00:00Z",
            "timezone": "Europe/Zurich",
            "geo": {"geometry": {"type": "Point", "coordinates": [8.9511, 46.0037]}},
            "entities": [{"name": "Lugano Arena", "type": "venue"}],
        },
        {
            "id": "phq-sports-1",
            "title": "Derby Match",
            "category": "sports",
            "start": "2099-10-01T18:30:00Z",
            "geo": {"geometry": {"type": "Point", "coordinates": [8.95, 46.0]}},
            "entities": [{"name": "Cornaredo Stadium", "type": "venue"}],
        },
        {
            "id": "phq-festival-min",
            "title": "Town Festival",
            "category": "festivals",
            "start": "2099-11-15T10:00:00Z",
            # no end, no geo, no entities -> exercises optional-field handling.
            "entities": [],
        },
        {
            "id": "phq-no-title",
            "category": "concerts",
            "start": "2099-12-01T20:00:00Z",
        },
    ],
}


@respx.mock
@pytest.mark.anyio
async def test_predicthq_normalizes_events() -> None:
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=_FIXTURE))

    adapter = PredictHQAdapter(token="test-token")
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    # The no-title record is skipped.
    assert len(events) == 3
    by_title = {e.title: e for e in events}

    concert = by_title["Open-Air Concert"]
    assert concert.category is EventCategory.MUSIC
    assert concert.status is EventStatus.SCHEDULED
    assert concert.venue.name == "Lugano Arena"
    # GeoJSON [lon, lat] correctly unpacked.
    assert concert.venue.latitude == pytest.approx(46.0037)
    assert concert.venue.longitude == pytest.approx(8.9511)
    assert concert.ends_at is not None
    # Source-link invariant: every event links back to its PredictHQ record.
    assert concert.sources[0].name == "predicthq"
    assert str(concert.sources[0].url) == "https://api.predicthq.com/v1/events/phq-concert-1/"

    assert by_title["Derby Match"].category is EventCategory.SPORTS

    festival = by_title["Town Festival"]
    assert festival.category is EventCategory.FESTIVALS
    assert festival.ends_at is None
    assert festival.venue.name == "Unknown venue"
    assert festival.venue.latitude is None


@respx.mock
@pytest.mark.anyio
async def test_predicthq_category_fallback_to_community() -> None:
    payload = {
        "results": [
            {
                "id": "phq-unknown-cat",
                "title": "Mystery Gathering",
                "category": "severe-weather",  # unmapped -> COMMUNITY fallback.
                "start": "2099-09-01T19:00:00Z",
            }
        ]
    }
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=payload))

    adapter = PredictHQAdapter(token="test-token")
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    assert len(events) == 1
    assert events[0].category is EventCategory.COMMUNITY
