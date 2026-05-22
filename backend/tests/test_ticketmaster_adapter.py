"""Ticketmaster adapter tests (offline, respx-mocked)."""

from __future__ import annotations

import httpx
import pytest
import respx

from eva_api.adapters.ticketmaster import TicketmasterAdapter
from eva_api.models import EventCategory, EventStatus

_ENDPOINT = "https://app.ticketmaster.com/discovery/v2/events.json"

# A small recorded-looking payload: one Music event, one cancelled Sports event, and one
# event missing optional fields (no classification, no venue location, localDate only).
_FIXTURE = {
    "_embedded": {
        "events": [
            {
                "id": "evt-music-1",
                "name": "Jazz Night at the Hall",
                "url": "https://www.ticketmaster.com/event/evt-music-1",
                "dates": {
                    "start": {"dateTime": "2099-09-01T19:00:00Z"},
                    "status": {"code": "onsale"},
                },
                "classifications": [{"segment": {"name": "Music"}}],
                "images": [{"url": "https://img.example.com/music-1.jpg"}],
                "_embedded": {
                    "venues": [
                        {
                            "name": "Lugano Arena",
                            "city": {"name": "Lugano"},
                            "location": {"latitude": "46.0037", "longitude": "8.9511"},
                        }
                    ]
                },
            },
            {
                "id": "evt-sports-cancelled",
                "name": "Hockey Match (Cancelled)",
                "url": "https://www.ticketmaster.com/event/evt-sports-cancelled",
                "dates": {
                    "start": {"dateTime": "2099-10-01T18:30:00Z"},
                    "status": {"code": "cancelled"},
                },
                "classifications": [{"segment": {"name": "Sports"}}],
                "images": [],
                "_embedded": {"venues": [{"name": "Ice Rink"}]},
            },
            {
                "id": "evt-minimal",
                "name": "Mystery Event",
                "url": "https://www.ticketmaster.com/event/evt-minimal",
                "dates": {"start": {"localDate": "2099-11-15"}},
                "classifications": [],
                "images": [],
            },
        ]
    }
}


@respx.mock
@pytest.mark.anyio
async def test_ticketmaster_normalizes_events() -> None:
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=_FIXTURE))

    adapter = TicketmasterAdapter(api_key="test-key")
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    assert len(events) == 3

    by_title = {e.title: e for e in events}

    # Music event: category mapped, venue + coords + city populated, image + source URL.
    music = by_title["Jazz Night at the Hall"]
    assert music.category is EventCategory.MUSIC
    assert music.status is EventStatus.SCHEDULED
    assert music.venue.name == "Lugano Arena"
    assert music.venue.city == "Lugano"
    assert music.venue.latitude == pytest.approx(46.0037)
    assert str(music.image_url) == "https://img.example.com/music-1.jpg"
    assert music.sources[0].name == "ticketmaster"
    assert str(music.sources[0].url) == "https://www.ticketmaster.com/event/evt-music-1"

    # Cancelled event: status mapped, Sports category.
    cancelled = by_title["Hockey Match (Cancelled)"]
    assert cancelled.category is EventCategory.SPORTS
    assert cancelled.status is EventStatus.CANCELLED

    # Minimal event: no classification -> COMMUNITY fallback; localDate parsed; no image.
    minimal = by_title["Mystery Event"]
    assert minimal.category is EventCategory.COMMUNITY
    assert minimal.image_url is None
    assert minimal.venue.name == "Unknown venue"
    assert minimal.sources[0].url is not None


@respx.mock
@pytest.mark.anyio
async def test_ticketmaster_skips_unnormalizable_event() -> None:
    payload = {
        "_embedded": {
            "events": [
                # No URL -> cannot satisfy the source-link invariant -> skipped.
                {
                    "id": "evt-no-url",
                    "name": "No Link Event",
                    "dates": {"start": {"dateTime": "2099-09-01T19:00:00Z"}},
                },
                # No start time -> skipped.
                {
                    "id": "evt-no-date",
                    "name": "No Date Event",
                    "url": "https://www.ticketmaster.com/event/evt-no-date",
                },
                # Valid -> kept.
                {
                    "id": "evt-ok",
                    "name": "Good Event",
                    "url": "https://www.ticketmaster.com/event/evt-ok",
                    "dates": {"start": {"dateTime": "2099-09-02T20:00:00Z"}},
                    "classifications": [{"segment": {"name": "Music"}}],
                },
            ]
        }
    }
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=payload))

    adapter = TicketmasterAdapter(api_key="test-key")
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    assert len(events) == 1
    assert events[0].title == "Good Event"
