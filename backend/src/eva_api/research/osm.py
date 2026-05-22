"""OpenStreetMap venue-signal gatherer — open-source analogue to Google Maps signals.

For a *located* venue (lat/lon present), query the OSM **Overpass API** for the venue's
own tags and a few nearby amenities, and turn them into small, attributable
:class:`Signal` snippets that feed venue profiling (genre/category priors,
"check this place" suggestions).

Compliance (CLAUDE.md): public data only (OSM is open data, ODbL), attribution kept
(each signal links back to its openstreetmap.org element), never fabricates — any
error or absence of data degrades to ``[]``. Kept modest: at most a couple of signals.
"""

from __future__ import annotations

import logging

import httpx
from pydantic import HttpUrl, TypeAdapter, ValidationError

from eva_api.models.venue import Venue
from eva_api.models.venue_profile import ProfileSource
from eva_api.research.sources import Signal
from eva_api.settings import Settings

logger = logging.getLogger(__name__)

_URL = TypeAdapter(HttpUrl)
_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
_HTTP_TIMEOUT_SECONDS = 25.0  # Overpass can be slow.

# Radius (metres) around the venue point we treat as "nearby".
_NEARBY_RADIUS_M = 80

# Tags whose presence characterises a venue or its surroundings.
_PROFILE_TAG_KEYS = ("amenity", "leisure", "cuisine", "name")

# Amenity/leisure values we consider relevant to event venues.
_RELEVANT_AMENITIES = ("bar", "nightclub", "theatre", "cinema", "restaurant", "pub")
_RELEVANT_LEISURE = ("dance",)


def _build_overpass_query(latitude: float, longitude: float) -> str:
    """Overpass QL: nodes/ways/relations with relevant amenity/leisure tags within
    ``_NEARBY_RADIUS_M`` of the venue point, returned as JSON with tags + centre."""

    around = f"(around:{_NEARBY_RADIUS_M},{latitude},{longitude})"
    amenity_re = "|".join(_RELEVANT_AMENITIES)
    leisure_re = "|".join(_RELEVANT_LEISURE)
    return (
        "[out:json][timeout:20];"
        "("
        f'nwr["amenity"~"^({amenity_re})$"]{around};'
        f'nwr["leisure"~"^({leisure_re})$"]{around};'
        ");"
        "out tags center 10;"
    )


def _element_url(element: dict) -> str | None:
    """Public openstreetmap.org URL for an element, for attribution."""

    el_type = element.get("type")
    el_id = element.get("id")
    if el_type not in {"node", "way", "relation"} or el_id is None:
        return None
    return f"https://www.openstreetmap.org/{el_type}/{el_id}"


def _describe(tags: dict) -> str | None:
    """Build a short ``OSM amenity: ...; cuisine: ...`` description from element tags."""

    parts: list[str] = []
    for key in _PROFILE_TAG_KEYS:
        value = tags.get(key)
        if value:
            parts.append(f"{key}: {value}")
    if not parts:
        return None
    return "OSM " + "; ".join(parts)


def osm_signals(venue: Venue, settings: Settings) -> list[Signal]:
    """Gather a couple of attributable OSM signals for a located ``venue``.

    Requires ``venue.latitude``/``longitude`` (set them via the Nominatim geocoder);
    otherwise returns ``[]``. Defensive against network/parse errors. Public OSM data
    only, attribution preserved, never fabricates.
    """

    if venue.latitude is None or venue.longitude is None:
        logger.info("OSM signals skipped for %s (no coordinates)", venue.name)
        return []

    query = _build_overpass_query(venue.latitude, venue.longitude)

    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            resp = client.post(_OVERPASS_URL, data={"data": query})
            resp.raise_for_status()
            elements = resp.json().get("elements", [])
    except (httpx.HTTPError, ValueError) as exc:  # pragma: no cover - network
        logger.warning("Overpass gather failed for %s: %s", venue.name, exc)
        return []

    signals: list[Signal] = []
    for element in elements:
        if not isinstance(element, dict):
            continue
        tags = element.get("tags")
        if not isinstance(tags, dict):
            continue
        text = _describe(tags)
        url = _element_url(element)
        if not text or not url:
            continue
        try:
            source = ProfileSource(name="osm", url=_URL.validate_python(url))
        except (ValueError, TypeError, ValidationError) as exc:  # bad URL -> skip, never fabricate
            logger.warning("OSM element produced an invalid source url %r: %s", url, exc)
            continue
        signals.append(Signal(source=source, text=text))
        # Keep it modest (a couple of signals).
        if len(signals) >= 2:
            break

    return signals
