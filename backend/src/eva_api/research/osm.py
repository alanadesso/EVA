"""OpenStreetMap venue-signal gatherer — open-source analogue to Google Maps signals.

Two entry points, both backed by the OSM **Overpass API**:

* :func:`osm_signals` — for an *already-known* venue, gather a couple of attributable
  signal snippets from neighbouring amenities (feeds venue profiling).
* :func:`discover_city_venues` — for a city centre + radius, discover named bars /
  clubs / theatres / restaurants / cafes / galleries and return them as :class:`Venue`
  records (feeds ``/places`` so we surface more than the hand-curated seed).

Compliance (CLAUDE.md): public data only (OSM is open data, ODbL), attribution kept
(each signal links back to its openstreetmap.org element), never fabricates — any
error or absence of data degrades to ``[]``. Kept modest: bounded result counts.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from pydantic import HttpUrl, TypeAdapter, ValidationError

from eva_api.data.cities import City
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

# For city-wide venue DISCOVERY (vs the nearby-signals scan above) we cast a slightly
# wider net so the result covers daytime places too (cafes / art galleries) — useful
# for "places to check" suggestions, not just nightlife.
_DISCOVERY_AMENITIES = (
    "bar",
    "nightclub",
    "theatre",
    "cinema",
    "restaurant",
    "pub",
    "cafe",
    "biergarten",
    "music_venue",
    "arts_centre",
)
_DISCOVERY_TOURISM = ("gallery", "museum")
_DISCOVERY_LEISURE = ("dance",)

# Overpass POST timeout for the larger discovery query — kept under the gateway's hard
# cap. Discovery is a per-city operation hit at most once per /places cache cycle.
_DISCOVERY_TIMEOUT_SECONDS = 30.0
# Bound how many elements Overpass may return, so a dense city centre doesn't blow up
# memory or downstream processing. The /places cap shrinks this further anyway.
_DISCOVERY_MAX_RESULTS = 60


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
        # Overpass usage policy asks clients to identify themselves; reuse the
        # already-configured descriptive UA (no extra setting needed).
        headers = {"User-Agent": settings.nominatim_user_agent}
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS, headers=headers) as client:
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


# --------------------------------------------------------------------------------------
# City-wide venue DISCOVERY — feeds /places + the prewarm pipeline so we can surface
# more than just the hand-curated SEED_VENUES. Returns Venue records (not Signals).
# --------------------------------------------------------------------------------------
def _build_discovery_query(latitude: float, longitude: float, radius_m: int) -> str:
    """Overpass QL: named bars / clubs / theatres / restaurants / cafes / galleries
    within ``radius_m`` of the city centre. ``out center`` so we get coordinates for
    ways/relations as well as nodes."""

    around = f"(around:{radius_m},{latitude},{longitude})"
    amenity_re = "|".join(_DISCOVERY_AMENITIES)
    tourism_re = "|".join(_DISCOVERY_TOURISM)
    leisure_re = "|".join(_DISCOVERY_LEISURE)
    return (
        "[out:json][timeout:25];"
        "("
        f'nwr["amenity"~"^({amenity_re})$"]["name"]{around};'
        f'nwr["tourism"~"^({tourism_re})$"]["name"]{around};'
        f'nwr["leisure"~"^({leisure_re})$"]["name"]{around};'
        ");"
        f"out tags center {_DISCOVERY_MAX_RESULTS};"
    )


def _element_coords(element: dict[str, Any]) -> tuple[float, float] | None:
    """Return (lat, lon) from a node's own coords, or from an Overpass ``center`` for
    ways/relations. ``None`` when neither is present."""

    if "lat" in element and "lon" in element:
        try:
            return float(element["lat"]), float(element["lon"])
        except (TypeError, ValueError):
            return None
    center = element.get("center")
    if isinstance(center, dict) and "lat" in center and "lon" in center:
        try:
            return float(center["lat"]), float(center["lon"])
        except (TypeError, ValueError):
            return None
    return None


def _element_type(tags: dict[str, Any]) -> str | None:
    """Pick the most descriptive type tag (amenity > tourism > leisure)."""

    for key in ("amenity", "tourism", "leisure"):
        value = tags.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _element_website(tags: dict[str, Any]) -> HttpUrl | None:
    """Promote an OSM ``website`` / ``contact:website`` tag to a validated ``HttpUrl``.

    OSM data is messy — many entries store URLs without a scheme. Try as-is first, then
    prepend ``https://`` as a last resort; give up silently on anything still invalid
    (never fabricate a website).
    """

    for key in ("website", "contact:website"):
        raw = tags.get(key)
        if not isinstance(raw, str) or not raw.strip():
            continue
        candidate = raw.strip()
        for attempt in (candidate, f"https://{candidate}"):
            try:
                return _URL.validate_python(attempt)
            except (ValueError, TypeError, ValidationError):
                continue
    return None


def discover_city_venues(
    city: City,
    settings: Settings,
    *,
    limit: int = _DISCOVERY_MAX_RESULTS,
) -> list[Venue]:
    """Discover named venues within ``city.radius_km`` of ``city`` centre via Overpass.

    Returns :class:`Venue` records ready to be paired with the existing card generator.
    Skips elements without a name (CLAUDE.md: never fabricate). Defensive against any
    network / parse failure — degrades to ``[]``. Bounded by ``limit`` and the
    Overpass-side ``out`` cap.
    """

    radius_m = max(1, int(city.radius_km * 1000))
    query = _build_discovery_query(city.latitude, city.longitude, radius_m)

    try:
        headers = {"User-Agent": settings.nominatim_user_agent}
        with httpx.Client(timeout=_DISCOVERY_TIMEOUT_SECONDS, headers=headers) as client:
            resp = client.post(_OVERPASS_URL, data={"data": query})
            resp.raise_for_status()
            body = resp.json()
        # Overpass should return a dict with an ``elements`` list, but on overload its
        # gateway sometimes returns a JSON list / string error envelope. Treat anything
        # non-dict as "no elements" so the documented "never raises" contract holds.
        if not isinstance(body, dict):
            logger.warning(
                "Overpass discovery for %s returned non-dict body (%s)",
                city.id,
                type(body).__name__,
            )
            return []
        elements = body.get("elements") or []
    except (httpx.HTTPError, ValueError) as exc:  # pragma: no cover - network
        logger.warning("Overpass discovery failed for %s: %s", city.id, exc)
        return []

    venues: list[Venue] = []
    seen_names: set[tuple[str, float, float]] = set()
    for element in elements:
        if not isinstance(element, dict):
            continue
        tags = element.get("tags")
        if not isinstance(tags, dict):
            continue

        name = tags.get("name")
        if not isinstance(name, str) or not name.strip():
            # No name → never fabricate one.
            continue
        name = name.strip()

        coords = _element_coords(element)
        if coords is None:
            # No coordinates → can't render on the map and inherits no useful prior.
            # Importantly: do NOT mark this name as "seen" yet, so a later element with
            # the same name and valid coords still wins its slot.
            continue
        lat, lon = coords

        # Dedupe within the discovery batch by name + rounded coords (OSM commonly has
        # both a node and a way for the same venue). Keying on coords too means two
        # genuinely distinct venues sharing a generic name (e.g. "Caffè Roma") in
        # different parts of the city are kept separately — only true duplicates merge.
        key = (name.lower(), round(lat, 3), round(lon, 3))
        if key in seen_names:
            continue
        seen_names.add(key)

        try:
            venues.append(
                Venue(
                    name=name,
                    type=_element_type(tags),
                    latitude=lat,
                    longitude=lon,
                    timezone=city.timezone,
                    city=city.name,
                    website=_element_website(tags),
                )
            )
        except ValidationError as exc:  # pragma: no cover - defensive
            logger.warning(
                "OSM discovery: invalid venue from element %r: %s",
                element.get("id"),
                exc,
            )
            continue

        if len(venues) >= limit:
            break

    logger.info("OSM discovery: %d venue(s) for %s", len(venues), city.id)
    return venues
