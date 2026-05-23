"""Eventbrite adapter tests (offline, respx-mocked).

Eventbrite's public event search was deprecated in 2020; the adapter only reads from the
org-scoped endpoint with an OAuth token. These tests mock that endpoint and exercise
normalisation, status mapping, category mapping, geo post-filtering, and pagination.
"""

from __future__ import annotations

import httpx
import pytest
import respx

from eva_api.adapters.eventbrite import EventbriteAdapter
from eva_api.models import EventCategory, EventStatus

_ORG_ID = "987654321"
_ENDPOINT = f"https://www.eventbriteapi.com/v3/organizations/{_ORG_ID}/events/"

# Two in-radius events + one cancelled, one out-of-radius (should be dropped by the
# geo post-filter), and one missing url (should be skipped — never-invent invariant).
_FIXTURE_PAGE_1 = {
    "events": [
        {
            "id": "eb-music",
            "name": {"text": "Jazz Night at LAC", "html": "<p>Jazz Night at LAC</p>"},
            "description": {"text": "Modern jazz with a Swiss trio.", "html": None},
            "url": "https://eventbrite.com/e/jazz-night-eb-music",
            "start": {"utc": "2099-09-01T17:00:00Z", "timezone": "Europe/Zurich"},
            "end": {"utc": "2099-09-01T20:00:00Z", "timezone": "Europe/Zurich"},
            "status": "live",
            "logo": {"url": "https://img.eventbrite.com/eb-music.jpg"},
            "venue": {
                "id": "loc-lac",
                "name": "LAC Lugano",
                "address": {
                    "city": "Lugano",
                    "latitude": "46.0037",
                    "longitude": "8.9511",
                    "country": "CH",
                },
            },
            "category": {"id": "103", "name": "Music"},
        },
        {
            "id": "eb-cancelled",
            "name": {"text": "Cancelled Workshop"},
            "url": "https://eventbrite.com/e/cancelled-workshop-eb-cancelled",
            "start": {"utc": "2099-10-01T18:00:00Z"},
            "status": "canceled",
            "venue": {
                "name": "Studio Foce",
                "address": {"city": "Lugano", "latitude": "45.9985", "longitude": "8.9492"},
            },
            "category": {"id": "102"},  # Science & Tech → CONFERENCES
        },
        {
            "id": "eb-out-of-range",
            "name": {"text": "Far-away Festival"},
            "url": "https://eventbrite.com/e/eb-out-of-range",
            "start": {"utc": "2099-11-01T12:00:00Z"},
            "status": "live",
            "venue": {
                "name": "Berlin Park",
                "address": {"city": "Berlin", "latitude": "52.5200", "longitude": "13.4050"},
            },
            "category": {"id": "103"},
        },
        {
            "id": "eb-no-url",
            "name": {"text": "No URL Event"},
            "url": None,
            "start": {"utc": "2099-09-09T18:00:00Z"},
            "status": "live",
            "venue": {"name": "Somewhere"},
            "category": {"id": "103"},
        },
    ],
    "pagination": {"has_more_items": True, "continuation": "page-2-token"},
}

# Page 2: one more event + an "online_event" with no venue coords (kept by the post-filter
# because we don't drop events without coords — they may be online or under-geocoded).
_FIXTURE_PAGE_2 = {
    "events": [
        {
            "id": "eb-online",
            "name": {"text": "Online Webinar"},
            "url": "https://eventbrite.com/e/online-webinar-eb-online",
            "start": {"utc": "2099-12-05T17:00:00Z"},
            "status": "live",
            "online_event": True,
            "venue": None,
            "category": {"id": "101"},  # Business & Professional → CONFERENCES
        },
    ],
    "pagination": {"has_more_items": False, "continuation": None},
}


@respx.mock
@pytest.mark.anyio
async def test_eventbrite_paginates_and_normalises() -> None:
    route = respx.get(_ENDPOINT).mock(
        side_effect=[
            httpx.Response(200, json=_FIXTURE_PAGE_1),
            httpx.Response(200, json=_FIXTURE_PAGE_2),
        ]
    )

    adapter = EventbriteAdapter(oauth_token="oauth-tok", organization_id=_ORG_ID)
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=120)

    # Berlin event filtered out by geo (~840 km from Lugano); no-url event skipped.
    # 5 raw → 4 normalised (after geo filter drops Berlin).
    titles = {e.title for e in events}
    assert titles == {
        "Jazz Night at LAC",
        "Cancelled Workshop",
        "Online Webinar",
    }
    assert route.call_count == 2


@respx.mock
@pytest.mark.anyio
async def test_eventbrite_maps_status_and_category() -> None:
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=_FIXTURE_PAGE_2))

    adapter = EventbriteAdapter(oauth_token="oauth-tok", organization_id=_ORG_ID)
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=120)

    online = events[0]
    assert online.category is EventCategory.CONFERENCES
    assert online.status is EventStatus.SCHEDULED
    assert online.venue.name == "Unknown venue"  # no venue → safe fallback


@respx.mock
@pytest.mark.anyio
async def test_eventbrite_sends_bearer_token_and_expand_params() -> None:
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=_FIXTURE_PAGE_2))

    adapter = EventbriteAdapter(oauth_token="oauth-tok", organization_id=_ORG_ID)
    await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    req = respx.calls.last.request
    assert req.headers["Authorization"] == "Bearer oauth-tok"
    qs = req.url.params
    assert qs["expand"] == "venue,category"
    assert qs["status"] == "live"
    assert "start_date.range_start" in qs
    assert "start_date.range_end" in qs


@respx.mock
@pytest.mark.anyio
async def test_eventbrite_cancelled_event_maps_to_cancelled_status() -> None:
    respx.get(_ENDPOINT).mock(return_value=httpx.Response(200, json=_FIXTURE_PAGE_1))

    adapter = EventbriteAdapter(oauth_token="oauth-tok", organization_id=_ORG_ID)
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)
    cancelled = next(e for e in events if e.title == "Cancelled Workshop")
    assert cancelled.status is EventStatus.CANCELLED
    assert cancelled.category is EventCategory.CONFERENCES
