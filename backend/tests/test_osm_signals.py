"""Offline tests for the OSM/Overpass venue-signal gatherer.

No network: the Overpass endpoint is mocked with ``respx``. These verify that Overpass
elements become attributed :class:`Signal`s (``name == "osm"`` + openstreetmap.org URL),
that an un-located venue yields ``[]`` (no fabrication without coordinates), and that any
error degrades to ``[]``.
"""

from __future__ import annotations

import httpx
import respx

from eva_api.models.venue import Venue
from eva_api.research.osm import _OVERPASS_URL, osm_signals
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
