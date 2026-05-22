"""Songkick adapter tests (offline, respx-mocked)."""

from __future__ import annotations

import httpx
import pytest
import respx

from eva_api.adapters.songkick import SongkickAdapter
from eva_api.models import EventCategory, EventStatus

_ENDPOINT = "https://api.songkick.com/api/3.0/events.json"

# Recorded-looking payload: a concert, a cancelled show, a festival missing optional fields
# (date only, no venue coords), plus one record missing its uri (must be skipped).
_FIXTURE = {
    "resultsPage": {
        "status": "ok",
        "results": {
            "event": [
                {
                    "id": 111,
                    "displayName": "Band X at the Hall",
                    "type": "Concert",
                    "status": "ok",
                    "uri": "https://www.songkick.com/concerts/111",
                    "start": {"date": "2099-09-01", "datetime": "2099-09-01T20:00:00+0200"},
                    "venue": {
                        "displayName": "Studio Foce",
                        "lat": 46.0037,
                        "lng": 8.9511,
                        "metroArea": {"displayName": "Lugano"},
                    },
                },
                {
                    "id": 222,
                    "displayName": "Cancelled Gig",
                    "type": "Concert",
                    "status": "cancelled",
                    "uri": "https://www.songkick.com/concerts/222",
                    "start": {"date": "2099-10-01"},
                    "venue": {"displayName": "Club Z"},
                },
                {
                    "id": 333,
                    "displayName": "Summer Festival",
                    "type": "Festival",
                    "status": "ok",
                    "uri": "https://www.songkick.com/festivals/333",
                    "start": {"date": "2099-07-20"},
                    # no venue -> exercises optional-field handling.
                },
                {
                    "id": 444,
                    "displayName": "No Link Show",
                    "type": "Concert",
                    "status": "ok",
                    "start": {"date": "2099-08-01"},
                },
            ]
        },
    }
}


@respx.mock
@pytest.mark.anyio
async def test_songkick_normalizes_events() -> None:
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=_FIXTURE))

    adapter = SongkickAdapter(api_key="test-key")
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    # The uri-less record is skipped.
    assert len(events) == 3
    by_title = {e.title: e for e in events}

    concert = by_title["Band X at the Hall"]
    assert concert.category is EventCategory.MUSIC
    assert concert.status is EventStatus.SCHEDULED
    assert concert.venue.name == "Studio Foce"
    assert concert.venue.city == "Lugano"
    assert concert.venue.latitude == pytest.approx(46.0037)
    assert concert.sources[0].name == "songkick"
    assert str(concert.sources[0].url) == "https://www.songkick.com/concerts/111"

    cancelled = by_title["Cancelled Gig"]
    assert cancelled.status is EventStatus.CANCELLED
    assert cancelled.venue.latitude is None

    festival = by_title["Summer Festival"]
    assert festival.category is EventCategory.FESTIVALS
    assert festival.venue.name == "Unknown venue"


@respx.mock
@pytest.mark.anyio
async def test_songkick_handles_empty_results() -> None:
    respx.get(_ENDPOINT).mock(
        return_value=httpx.Response(200, json={"resultsPage": {"status": "ok", "results": {}}})
    )

    adapter = SongkickAdapter(api_key="test-key")
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    assert events == []
