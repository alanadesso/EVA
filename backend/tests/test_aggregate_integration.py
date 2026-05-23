"""Integration probe for ``registry.aggregate()``.

Exercises the full fan-out + dedup path with two real adapters keyed simultaneously
(Ticketmaster + Eventfrog), confirming:

* both sources contribute to the union,
* an event surfaced by both sources collapses to a single canonical record with both
  source URLs preserved (CLAUDE.md dedup invariant),
* a 5xx on one adapter doesn't take the other down (graceful degradation).

Everything is offline (respx-mocked); no live HTTP.
"""

from __future__ import annotations

import httpx
import pytest
import respx

from eva_api.adapters.registry import aggregate
from eva_api.settings import Settings

_TM_ENDPOINT = "https://app.ticketmaster.com/discovery/v2/events.json"
_EF_EVENTS_ENDPOINT = "https://api.eventfrog.net/public/v1/events"
_EF_LOCATIONS_ENDPOINT = "https://api.eventfrog.net/public/v1/locations"

# Cross-source duplicate: same title + same venue + same date appears in both feeds.
# Dedup must collapse these into one canonical event carrying both source URLs.
_SHARED_TITLE = "OSI Symphony Night"
_SHARED_VENUE_NAME = "LAC Lugano"
_SHARED_DATE = "2099-09-01T19:00:00+02:00"

_TM_FIXTURE = {
    "_embedded": {
        "events": [
            {
                "id": "tm-shared",
                "name": _SHARED_TITLE,
                "url": "https://www.ticketmaster.com/event/tm-shared",
                "dates": {
                    "start": {"dateTime": "2099-09-01T17:00:00Z"},  # same instant in UTC
                    "status": {"code": "onsale"},
                },
                "classifications": [{"segment": {"name": "Music"}}],
                "images": [{"url": "https://img.example.com/tm-shared.jpg"}],
                "_embedded": {
                    "venues": [
                        {
                            "name": _SHARED_VENUE_NAME,
                            "city": {"name": "Lugano"},
                            "location": {"latitude": "46.0037", "longitude": "8.9511"},
                        }
                    ]
                },
            },
            {
                "id": "tm-unique",
                "name": "Hockey Match",
                "url": "https://www.ticketmaster.com/event/tm-unique",
                "dates": {
                    "start": {"dateTime": "2099-10-15T18:30:00Z"},
                    "status": {"code": "onsale"},
                },
                "classifications": [{"segment": {"name": "Sports"}}],
                "images": [],
                "_embedded": {
                    "venues": [
                        {
                            "name": "Resega Ice Rink",
                            "city": {"name": "Lugano"},
                            "location": {"latitude": "46.0500", "longitude": "8.9700"},
                        }
                    ]
                },
            },
        ]
    }
}

_EF_EVENTS_FIXTURE = {
    "totalNumberOfResources": 2,
    "events": [
        {
            "id": "ef-shared",
            "rubricId": 908,  # Concerts → MUSIC
            "title": {"en": _SHARED_TITLE},
            "url": "https://eventfrog.ch/en/p/ef-shared.html",
            "begin": _SHARED_DATE,
            "end": "2099-09-01T22:00:00+02:00",
            "published": True,
            "visible": True,
            "locationIds": ["loc-lac"],
        },
        {
            "id": "ef-unique",
            "rubricId": 914,  # Parties → NIGHTLIFE
            "title": {"en": "Late-night Party"},
            "url": "https://eventfrog.ch/en/p/ef-unique.html",
            "begin": "2099-09-09T22:00:00+02:00",
            "published": True,
            "visible": True,
            "locationIds": ["loc-foce"],
        },
    ],
}

_EF_LOCATIONS_FIXTURE = {
    "totalNumberOfResources": 2,
    "locations": [
        {
            "id": "loc-lac",
            "title": {"en": _SHARED_VENUE_NAME},
            "city": "Lugano",
            "lat": 46.0037,
            "lng": 8.9511,
        },
        {
            "id": "loc-foce",
            "title": {"en": "Teatro Foce"},
            "city": "Lugano",
            "lat": 45.9985,
            "lng": 8.9492,
        },
    ],
}


def _settings_with_both_adapters() -> Settings:
    """A Settings instance with ticketmaster + eventfrog keyed and other adapters off."""
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        ticketmaster_consumer_key="tm-test-key",
        eventfrog_api_key="ef-test-key",
        # Disable everything else explicitly so the probe only exercises these two.
        predicthq_token=None,
        songkick_api_key=None,
        bandsintown_app_id=None,
        aihub_api_key=None,
        research_scraping_enabled=False,
    )


@respx.mock
@pytest.mark.anyio
async def test_aggregate_unions_and_dedupes_cross_source_duplicates() -> None:
    respx.get(_TM_ENDPOINT).mock(return_value=httpx.Response(200, json=_TM_FIXTURE))
    respx.get(_EF_EVENTS_ENDPOINT).mock(return_value=httpx.Response(200, json=_EF_EVENTS_FIXTURE))
    respx.get(_EF_LOCATIONS_ENDPOINT).mock(
        return_value=httpx.Response(200, json=_EF_LOCATIONS_FIXTURE)
    )

    events = await aggregate(_settings_with_both_adapters())

    titles = {e.title for e in events}
    # 4 raw events (2 TM + 2 EF) — the OSI shared event collapses to 1 → 3 unique.
    assert titles == {_SHARED_TITLE, "Hockey Match", "Late-night Party"}
    assert len(events) == 3

    shared = next(e for e in events if e.title == _SHARED_TITLE)
    source_names = {s.name for s in shared.sources}
    # Both attributions preserved (CLAUDE.md source-link invariant on merge).
    assert source_names == {"ticketmaster", "eventfrog"}


@respx.mock
@pytest.mark.anyio
async def test_aggregate_survives_one_adapter_failing() -> None:
    """If Eventfrog 500s, Ticketmaster events still surface (no all-or-nothing failure)."""
    respx.get(_TM_ENDPOINT).mock(return_value=httpx.Response(200, json=_TM_FIXTURE))
    respx.get(_EF_EVENTS_ENDPOINT).mock(return_value=httpx.Response(500))

    events = await aggregate(_settings_with_both_adapters())

    # Only the two TM events come through; eventfrog's failure was isolated.
    titles = {e.title for e in events}
    assert titles == {_SHARED_TITLE, "Hockey Match"}
