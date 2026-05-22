"""Eventfrog adapter tests (offline, respx-mocked).

Eventfrog's API is partner-gated and not openly documented; this exercises the best-effort
normalizer against a plausible list shape (see the adapter docstring for the limitation).
"""

from __future__ import annotations

import httpx
import pytest
import respx

from eva_api.adapters.eventfrog import EventfrogAdapter
from eva_api.models import EventCategory, EventStatus

_ENDPOINT = "https://api.eventfrog.ch/api/v1/events"

# Recorded-looking payload: a concert, a cancelled theatre show, a community event missing
# optional fields (no end, no image, no coords), plus one record missing its link (skipped).
_FIXTURE = {
    "events": [
        {
            "id": "ef-1",
            "title": "Jazz at LAC",
            "category": "Concert",
            "status": "scheduled",
            "start": "2099-09-01T19:00:00+02:00",
            "end": "2099-09-01T22:00:00+02:00",
            "link": "https://eventfrog.ch/en/p/ef-1.html",
            "image": "https://img.eventfrog.ch/ef-1.jpg",
            "location": {
                "name": "LAC Lugano",
                "city": "Lugano",
                "latitude": 46.0037,
                "longitude": 8.9511,
            },
        },
        {
            "id": "ef-2",
            "title": "Cancelled Play",
            "category": "Theatre",
            "status": "cancelled",
            "start": "2099-10-01T20:00:00+02:00",
            "link": "https://eventfrog.ch/en/p/ef-2.html",
            "location": {"name": "Teatro Foce", "city": "Lugano"},
        },
        {
            "id": "ef-3",
            "title": "Neighbourhood Meetup",
            "category": "unknown-thing",
            "start": "2099-11-01T18:00:00+01:00",
            "link": "https://eventfrog.ch/en/p/ef-3.html",
            # no end, no image, no location.
        },
        {
            "id": "ef-4",
            "title": "No Link Event",
            "category": "Music",
            "start": "2099-12-01T20:00:00+01:00",
        },
    ]
}


@respx.mock
@pytest.mark.anyio
async def test_eventfrog_normalizes_events() -> None:
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=_FIXTURE))

    adapter = EventfrogAdapter(api_key="test-key")
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    # The link-less record is skipped.
    assert len(events) == 3
    by_title = {e.title: e for e in events}

    jazz = by_title["Jazz at LAC"]
    assert jazz.category is EventCategory.MUSIC
    assert jazz.status is EventStatus.SCHEDULED
    assert jazz.venue.name == "LAC Lugano"
    assert jazz.venue.city == "Lugano"
    assert jazz.venue.latitude == pytest.approx(46.0037)
    assert jazz.ends_at is not None
    assert str(jazz.image_url) == "https://img.eventfrog.ch/ef-1.jpg"
    assert jazz.sources[0].name == "eventfrog"
    assert str(jazz.sources[0].url) == "https://eventfrog.ch/en/p/ef-1.html"

    cancelled = by_title["Cancelled Play"]
    assert cancelled.category is EventCategory.THEATRE
    assert cancelled.status is EventStatus.CANCELLED

    # Unknown category -> COMMUNITY fallback; missing optionals tolerated.
    meetup = by_title["Neighbourhood Meetup"]
    assert meetup.category is EventCategory.COMMUNITY
    assert meetup.ends_at is None
    assert meetup.image_url is None
    assert meetup.venue.name == "Unknown venue"


@respx.mock
@pytest.mark.anyio
async def test_eventfrog_accepts_bare_array() -> None:
    payload = [
        {
            "id": "ef-bare",
            "title": "Bare Array Event",
            "category": "Festival",
            "start": "2099-09-09T12:00:00+02:00",
            "link": "https://eventfrog.ch/en/p/ef-bare.html",
        }
    ]
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=payload))

    adapter = EventfrogAdapter(api_key="test-key")
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    assert len(events) == 1
    assert events[0].category is EventCategory.FESTIVALS
