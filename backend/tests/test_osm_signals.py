"""Offline tests for the OSM/Overpass venue-signal gatherer.

No network: the Overpass endpoint is mocked with ``respx``. These verify that Overpass
elements become attributed :class:`Signal`s (``name == "osm"`` + openstreetmap.org URL),
that an un-located venue yields ``[]`` (no fabrication without coordinates), and that any
error degrades to ``[]``.
"""

from __future__ import annotations

import httpx
import respx

from eva_api.data.cities import CITIES
from eva_api.models.venue import Venue
from eva_api.research.osm import _OVERPASS_URL, discover_city_venues, osm_signals
from eva_api.settings import Settings

_PAYLOAD = {
    "elements": [
        {
            "type": "node",
            "id": 100,
            "lat": 45.999,
            "lon": 8.948,
            "tags": {"amenity": "bar", "name": "Jazz Corner", "cuisine": "wine"},
        },
        {
            "type": "way",
            "id": 200,
            "tags": {"leisure": "dance", "name": "Club Floor"},
        },
        {
            # No usable tags -> skipped.
            "type": "node",
            "id": 300,
            "tags": {},
        },
    ]
}


def _settings() -> Settings:
    return Settings(google_maps_api_key=None)


def _located_venue() -> Venue:
    return Venue(name="Jazz Corner", type="bar", city="Lugano", latitude=45.999, longitude=8.948)


@respx.mock
def test_osm_signals_build_attributed_signals() -> None:
    route = respx.post(_OVERPASS_URL).mock(return_value=httpx.Response(200, json=_PAYLOAD))

    signals = osm_signals(_located_venue(), _settings())

    assert route.called
    # The around-query carries the venue coordinates.
    body = route.calls.last.request.content.decode()
    assert "45.999" in body and "8.948" in body
    assert "around" in body

    # Modest: at most a couple of signals; the tag-less element is dropped.
    assert 1 <= len(signals) <= 2
    for signal in signals:
        assert signal.source.name == "osm"
        assert str(signal.source.url).startswith("https://www.openstreetmap.org/")
        assert signal.text.startswith("OSM ")

    first = signals[0]
    assert str(first.source.url) == "https://www.openstreetmap.org/node/100"
    assert "amenity: bar" in first.text


def test_osm_signals_without_coordinates_returns_empty() -> None:
    venue = Venue(name="Unlocated Bar", city="Lugano")
    assert osm_signals(venue, _settings()) == []


@respx.mock
def test_osm_signals_network_error_returns_empty() -> None:
    respx.post(_OVERPASS_URL).mock(side_effect=httpx.ConnectError("boom"))
    assert osm_signals(_located_venue(), _settings()) == []


@respx.mock
def test_osm_signals_http_error_returns_empty() -> None:
    respx.post(_OVERPASS_URL).mock(return_value=httpx.Response(500))
    assert osm_signals(_located_venue(), _settings()) == []


# --------------------------------------------------------------------------------------
# discover_city_venues: city-wide Overpass discovery → list[Venue].
# --------------------------------------------------------------------------------------
_DISCOVERY_PAYLOAD = {
    "elements": [
        {
            "type": "node",
            "id": 1,
            "lat": 46.003,
            "lon": 8.951,
            "tags": {"amenity": "bar", "name": "Bar Magnolia"},
        },
        {
            # Way with a center block (no top-level lat/lon).
            "type": "way",
            "id": 2,
            "center": {"lat": 46.004, "lon": 8.952},
            "tags": {
                "tourism": "gallery",
                "name": "Galleria Test",
                "website": "https://galleria-test.example",
            },
        },
        {
            # Same name as #1, lower-cased — collapsed by intra-batch dedupe.
            "type": "node",
            "id": 3,
            "lat": 46.0031,
            "lon": 8.9511,
            "tags": {"amenity": "bar", "name": "bar magnolia"},
        },
        {
            # No name → skipped (never fabricate).
            "type": "node",
            "id": 4,
            "lat": 46.005,
            "lon": 8.953,
            "tags": {"amenity": "bar"},
        },
        {
            # No coordinates → skipped.
            "type": "way",
            "id": 5,
            "tags": {"amenity": "restaurant", "name": "Ghost Trattoria"},
        },
    ]
}


@respx.mock
def test_discover_city_venues_returns_typed_venues() -> None:
    route = respx.post(_OVERPASS_URL).mock(
        return_value=httpx.Response(200, json=_DISCOVERY_PAYLOAD)
    )

    venues = discover_city_venues(CITIES["lugano"], _settings())

    assert route.called
    body = route.calls.last.request.content.decode()
    # The around-query scopes to the city centre + radius (km → m).
    assert "around" in body
    assert str(int(CITIES["lugano"].radius_km * 1000)) in body

    # Two venues survive: bar (with dedupe collapsing the duplicate), gallery.
    assert {v.name for v in venues} == {"Bar Magnolia", "Galleria Test"}

    by_name = {v.name: v for v in venues}
    bar = by_name["Bar Magnolia"]
    assert bar.type == "bar"
    assert bar.city == "Lugano"
    assert bar.timezone == CITIES["lugano"].timezone
    assert bar.latitude == 46.003 and bar.longitude == 8.951
    # No website tag on bar → None (never fabricate).
    assert bar.website is None

    gallery = by_name["Galleria Test"]
    assert gallery.type == "gallery"
    assert gallery.latitude == 46.004 and gallery.longitude == 8.952
    # Validated website propagated.
    assert str(gallery.website) == "https://galleria-test.example/"


@respx.mock
def test_discover_city_venues_respects_limit() -> None:
    payload = {
        "elements": [
            {
                "type": "node",
                "id": i,
                "lat": 46.0 + i * 0.0001,
                "lon": 8.95,
                "tags": {"amenity": "bar", "name": f"Bar {i}"},
            }
            for i in range(20)
        ]
    }
    respx.post(_OVERPASS_URL).mock(return_value=httpx.Response(200, json=payload))

    venues = discover_city_venues(CITIES["lugano"], _settings(), limit=5)
    assert len(venues) == 5


@respx.mock
def test_discover_city_venues_http_error_returns_empty() -> None:
    respx.post(_OVERPASS_URL).mock(return_value=httpx.Response(500))
    assert discover_city_venues(CITIES["lugano"], _settings()) == []
