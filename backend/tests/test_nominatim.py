"""Offline tests for the open-source Nominatim/OSM geocoder.

No network: the Nominatim ``/search`` endpoint is mocked with ``respx``. These verify
that ``geocode`` returns a ``GeoResult`` with the right coords, that the OSM-required
descriptive ``User-Agent`` header is sent, that ``geocode_venue`` fills coordinates on an
un-located venue and leaves a located one untouched, and that an empty response -> None.
"""

from __future__ import annotations

import httpx
import respx

from eva_api.geocoding.nominatim import GeoResult, geocode, geocode_venue
from eva_api.models.venue import Venue
from eva_api.settings import Settings

_BASE = "https://nominatim.openstreetmap.org"
_SEARCH = f"{_BASE}/search"

_RESULT = [
    {
        "place_id": "123456",
        "lat": "45.999",
        "lon": "8.948",
        "display_name": "LAC, Piazza Bernardino Luini, Lugano, Ticino, Switzerland",
    }
]


def _settings() -> Settings:
    return Settings(
        nominatim_base_url=_BASE,
        nominatim_user_agent="eva-poc/0.1 (test)",
        google_maps_api_key=None,
    )


@respx.mock
def test_geocode_returns_georesult_and_sends_user_agent() -> None:
    route = respx.get(_SEARCH).mock(return_value=httpx.Response(200, json=_RESULT))

    result = geocode("LAC Lugano", _settings())

    assert route.called
    request = route.calls.last.request
    # OSM usage policy: a descriptive User-Agent is required on every request.
    assert request.headers["User-Agent"] == "eva-poc/0.1 (test)"
    # Query params follow the spec.
    assert request.url.params["format"] == "json"
    assert request.url.params["limit"] == "1"
    assert request.url.params["countrycodes"] == "ch"

    assert isinstance(result, GeoResult)
    assert result.latitude == 45.999
    assert result.longitude == 8.948
    assert result.osm_place_id == "123456"
    assert "Lugano" in result.display_name


@respx.mock
def test_geocode_empty_response_returns_none() -> None:
    respx.get(_SEARCH).mock(return_value=httpx.Response(200, json=[]))
    assert geocode("Nonexistent place", _settings()) is None


@respx.mock
def test_geocode_network_error_returns_none() -> None:
    respx.get(_SEARCH).mock(side_effect=httpx.ConnectError("boom"))
    assert geocode("anything", _settings()) is None


@respx.mock
def test_geocode_venue_fills_coords_on_unlocated_venue() -> None:
    respx.get(_SEARCH).mock(return_value=httpx.Response(200, json=_RESULT))

    venue = Venue(name="LAC", city="Lugano")
    assert venue.latitude is None and venue.longitude is None

    located = geocode_venue(venue, _settings())

    assert located.latitude == 45.999
    assert located.longitude == 8.948
    # Same venue identity, just enriched.
    assert located.id == venue.id
    assert located.name == "LAC"


@respx.mock
def test_geocode_venue_leaves_located_venue_unchanged() -> None:
    route = respx.get(_SEARCH).mock(return_value=httpx.Response(200, json=_RESULT))

    venue = Venue(name="Already Located", city="Lugano", latitude=46.0, longitude=9.0)
    out = geocode_venue(venue, _settings())

    # No network call, and the object is returned untouched.
    assert not route.called
    assert out is venue
    assert out.latitude == 46.0
    assert out.longitude == 9.0


@respx.mock
def test_geocode_venue_failure_returns_venue_unchanged() -> None:
    respx.get(_SEARCH).mock(return_value=httpx.Response(200, json=[]))

    venue = Venue(name="Unfindable", city="Lugano")
    out = geocode_venue(venue, _settings())

    assert out is venue
    assert out.latitude is None
    assert out.longitude is None
