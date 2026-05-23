"""Eventfrog adapter tests (offline, respx-mocked).

Mocks the live Public API V1 endpoints (``api.eventfrog.net/public/v1/events`` +
``/locations``) — see the adapter docstring for the contract. Both endpoints are mocked
so the two-step fetch (events, then batched location lookup) is exercised end-to-end.
"""

from __future__ import annotations

import httpx
import pytest
import respx

from eva_api.adapters.eventfrog import EventfrogAdapter
from eva_api.models import EventCategory, EventStatus
from eva_api.settings import Settings

_EVENTS_ENDPOINT = "https://api.eventfrog.net/public/v1/events"
_LOCATIONS_ENDPOINT = "https://api.eventfrog.net/public/v1/locations"

# Two real Eventfrog locations + one event referencing an id we DON'T return from
# /locations, to exercise the "Unknown venue / locationAlias fallback" path.
_LOCATIONS_FIXTURE = {
    "totalNumberOfResources": 2,
    "locations": [
        {
            "id": "loc-lac",
            "title": {"de": "LAC Lugano", "en": "LAC Lugano", "fr": None, "it": None},
            "city": "Lugano",
            "lat": 46.0037,
            "lng": 8.9511,
            "addressLine": "Piazza Bernardino Luini 6",
            "country": "CH",
            "websiteUrl": "https://luganolac.ch",
        },
        {
            "id": "loc-foce",
            "title": {"de": "Teatro Foce", "en": None, "fr": None, "it": "Teatro Foce"},
            "city": "Lugano",
            "lat": 45.9985,
            "lng": 8.9492,
        },
    ],
}

# Fixture exercises: a top-level rubric (908 = Concerts → MUSIC), a cancelled event, a
# sold-out flag, an unpublished/invisible event (filtered out), a missing-title record
# (skipped), a missing-URL record (skipped), and one that references an unknown location
# id so the locationAlias fallback kicks in.
_EVENTS_FIXTURE = {
    "totalNumberOfResources": 7,
    "events": [
        {
            "id": "ef-jazz",
            "rubricId": 908,
            "title": {"de": None, "en": "Jazz at LAC", "fr": None, "it": "Jazz al LAC"},
            "url": "https://eventfrog.ch/en/p/ef-jazz.html",
            "begin": "2099-09-01T19:00:00+02:00",
            "end": "2099-09-01T22:00:00+02:00",
            "cancelled": False,
            "soldOut": False,
            "visible": True,
            "published": True,
            "locationIds": ["loc-lac"],
            "shortDescription": {"de": None, "en": "An evening of modern jazz."},
            "emblemToShow": {
                "url": "https://img.eventfrog.ch/ef-jazz.jpg",
                "width": 800,
                "height": 600,
            },
            "organizerName": "LAC",
        },
        {
            "id": "ef-cancelled",
            "rubricId": 917,  # Theatre & Stage
            "title": {"it": "Spettacolo annullato"},  # IT-only, en/de absent
            "url": "https://eventfrog.ch/it/p/ef-cancelled.html",
            "begin": "2099-10-01T20:00:00+02:00",
            "cancelled": True,
            "published": True,
            "locationIds": ["loc-foce"],
        },
        {
            "id": "ef-soldout",
            "rubricId": 914,  # Parties → NIGHTLIFE
            "title": {"en": "Sold-out Rave"},
            "url": "https://eventfrog.ch/en/p/ef-soldout.html",
            "begin": "2099-11-15T22:00:00+01:00",
            "soldOut": True,
            "published": True,
            "locationIds": ["loc-foce"],
        },
        {
            "id": "ef-online",
            "rubricId": 910,  # Courses & Seminars → CONFERENCES
            "title": {"en": "Online Workshop"},
            "url": "https://eventfrog.ch/en/p/ef-online.html",
            "begin": "2099-12-05T18:00:00+01:00",
            "published": True,
            "locationIds": ["loc-streaming-unknown"],  # not in _LOCATIONS_FIXTURE
            "locationAlias": {"en": "Online"},
        },
        {
            "id": "ef-unpublished",
            "rubricId": 908,
            "title": {"en": "Draft event"},
            "url": "https://eventfrog.ch/en/p/ef-unpublished.html",
            "begin": "2099-09-09T20:00:00+02:00",
            "published": False,
            "locationIds": ["loc-lac"],
        },
        {
            "id": "ef-no-title",
            "rubricId": 908,
            "title": {"en": None, "de": None},
            "url": "https://eventfrog.ch/en/p/ef-no-title.html",
            "begin": "2099-09-10T20:00:00+02:00",
            "published": True,
            "locationIds": ["loc-lac"],
        },
        {
            "id": "ef-no-url",
            "rubricId": 908,
            "title": {"en": "Has no URL"},
            "url": None,
            "begin": "2099-09-11T20:00:00+02:00",
            "published": True,
            "locationIds": ["loc-lac"],
        },
    ],
}


def _mock_eventfrog() -> None:
    """Wire respx routes for both Eventfrog endpoints used by the adapter."""
    respx.get(_EVENTS_ENDPOINT).mock(return_value=httpx.Response(200, json=_EVENTS_FIXTURE))
    respx.get(_LOCATIONS_ENDPOINT).mock(return_value=httpx.Response(200, json=_LOCATIONS_FIXTURE))


@respx.mock
@pytest.mark.anyio
async def test_eventfrog_normalises_published_events_only() -> None:
    _mock_eventfrog()
    adapter = EventfrogAdapter(api_key="test-key")

    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    # unpublished + missing-title + missing-url are all dropped: 7 raw → 4 normalised.
    assert {e.title for e in events} == {
        "Jazz at LAC",
        "Spettacolo annullato",
        "Sold-out Rave",
        "Online Workshop",
    }


@respx.mock
@pytest.mark.anyio
async def test_eventfrog_resolves_location_and_categories() -> None:
    _mock_eventfrog()
    adapter = EventfrogAdapter(api_key="test-key")

    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)
    by_title = {e.title: e for e in events}

    jazz = by_title["Jazz at LAC"]
    assert jazz.category is EventCategory.MUSIC
    assert jazz.status is EventStatus.SCHEDULED
    assert jazz.venue.name == "LAC Lugano"
    assert jazz.venue.city == "Lugano"
    assert jazz.venue.latitude == pytest.approx(46.0037)
    assert jazz.venue.longitude == pytest.approx(8.9511)
    assert jazz.ends_at is not None
    assert str(jazz.image_url) == "https://img.eventfrog.ch/ef-jazz.jpg"
    assert jazz.description == "An evening of modern jazz."
    assert jazz.sources[0].name == "eventfrog"
    assert str(jazz.sources[0].url) == "https://eventfrog.ch/en/p/ef-jazz.html"

    # IT-only title — the i18n fallback chain picks IT when en/de/fr are absent.
    cancelled = by_title["Spettacolo annullato"]
    assert cancelled.category is EventCategory.THEATRE
    assert cancelled.status is EventStatus.CANCELLED
    assert cancelled.venue.name == "Teatro Foce"

    soldout = by_title["Sold-out Rave"]
    assert soldout.category is EventCategory.NIGHTLIFE
    assert soldout.status is EventStatus.SOLD_OUT


@respx.mock
@pytest.mark.anyio
async def test_eventfrog_falls_back_to_location_alias_when_id_unresolved() -> None:
    _mock_eventfrog()
    adapter = EventfrogAdapter(api_key="test-key")

    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)
    online = next(e for e in events if e.title == "Online Workshop")

    # locationIds=['loc-streaming-unknown'] isn't in the fixture; the adapter falls back
    # to the event's locationAlias (no coords, but a meaningful venue name).
    assert online.venue.name == "Online"
    assert online.venue.latitude is None
    assert online.venue.longitude is None
    assert online.category is EventCategory.CONFERENCES


@respx.mock
@pytest.mark.anyio
async def test_eventfrog_uses_bearer_auth_and_geo_window_params() -> None:
    _mock_eventfrog()
    adapter = EventfrogAdapter(api_key="test-key")

    await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    # /locations is called last because the events fetch happens first. Walk back to
    # find the events request explicitly so we assert on the right call.
    events_request = next(c.request for c in respx.calls if c.request.url.path.endswith("/events"))
    assert events_request.headers["Authorization"] == "Bearer test-key"
    qs = events_request.url.params
    assert qs["lat"] == "46.0037"
    assert qs["lng"] == "8.9511"
    assert qs["r"] == "25"
    assert "from" in qs and "to" in qs  # ISO date window — values vary by run date.

    # And the /locations call was batched once for the two resolved ids + the unknown one.
    locations_request = next(
        c.request for c in respx.calls if c.request.url.path.endswith("/locations")
    )
    location_ids = locations_request.url.params.get_list("id")
    assert set(location_ids) == {"loc-lac", "loc-foce", "loc-streaming-unknown"}


@respx.mock
@pytest.mark.anyio
async def test_eventfrog_survives_locations_endpoint_failure() -> None:
    """If /locations 5xxs, events still surface with the locationAlias fallback —
    graceful degradation rather than aborting the whole adapter (CLAUDE.md)."""
    respx.get(_EVENTS_ENDPOINT).mock(return_value=httpx.Response(200, json=_EVENTS_FIXTURE))
    respx.get(_LOCATIONS_ENDPOINT).mock(return_value=httpx.Response(503))

    adapter = EventfrogAdapter(api_key="test-key")
    events = await adapter.fetch(latitude=46.0037, longitude=8.9511, radius_km=25, window_days=60)

    # Same 4 published events surface; venue names degrade to "Unknown venue" (no alias)
    # or the locationAlias when present.
    assert len(events) == 4
    assert {e.venue.name for e in events} == {"Unknown venue", "Online"}


# --- Settings sanitiser regression -----------------------------------------------------


def test_settings_strips_whitespace_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """`.env` lines with trailing whitespace / blank values normalise to clean strings
    or None — preventing a copy-paste-with-trailing-space from breaking Bearer auth."""
    monkeypatch.setenv("EVENTFROG_API_KEY", "  abc123  ")
    monkeypatch.setenv("TICKETMASTER_CONSUMER_KEY", "   ")
    monkeypatch.setenv("SUPABASE_URL", "")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.eventfrog_api_key == "abc123"
    assert settings.ticketmaster_consumer_key is None
    assert settings.supabase_url is None
    assert settings.ticketmaster_key is None  # the property also degrades cleanly


def test_settings_treats_inline_env_comment_as_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`.env` lines like ``EVENTBRITE_OAUTH_TOKEN=    # comment text here`` are read
    by python-dotenv as the LITERAL comment string (it doesn't strip `#` tails on
    unquoted values), which used to slip past the truthy adapter guards and produce
    a 401 from a bogus Bearer header. Values starting with ``#`` must resolve to None."""

    monkeypatch.setenv(
        "EVENTBRITE_OAUTH_TOKEN", "# private OAuth token of the connected organizer"
    )
    monkeypatch.setenv(
        "EVENTBRITE_ORGANIZATION_ID", "# the numeric org id whose events should be ingested"
    )
    monkeypatch.setenv("PREDICTHQ_TOKEN", "    # optional: cold-start density / dedup")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.eventbrite_oauth_token is None
    assert settings.eventbrite_organization_id is None
    assert settings.predicthq_token is None
