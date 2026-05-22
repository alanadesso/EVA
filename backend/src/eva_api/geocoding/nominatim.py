"""Nominatim (OpenStreetMap) geocoder — open-source, no API key.

A Google-Maps-free way to populate venue-registry coordinates for the PoC. An event
tied to a venue inherits the venue's coordinates (CLAUDE.md), so we only need to resolve
a venue *once* and store the result.

OSM usage policy (https://operations.osmfoundation.org/policies/nominatim/), respected:
- A descriptive ``User-Agent`` identifying the app is **required** on every request; we
  send ``settings.nominatim_user_agent``.
- At most **1 request/second**. A module-level monotonic guard sleeps to keep <=1 req/s
  across calls in this process. (For real volume, self-host Nominatim instead.)
- Public data only; results carry their OSM ``place_id`` for attribution/traceability.

All calls are defensive: any network/parse error or empty result degrades to ``None``
so the registry pipeline never crashes on a geocode miss.
"""

from __future__ import annotations

import logging
import threading
import time

import httpx
from pydantic import BaseModel

from eva_api.models.venue import Venue
from eva_api.settings import Settings

logger = logging.getLogger(__name__)

_HTTP_TIMEOUT_SECONDS = 15.0

# OSM allows <= 1 req/s. Serialise calls and enforce a minimum gap between them.
_MIN_INTERVAL_SECONDS = 1.0
_rate_lock = threading.Lock()
_last_call_monotonic = 0.0


class GeoResult(BaseModel):
    """A single resolved location from Nominatim."""

    latitude: float
    longitude: float
    display_name: str
    osm_place_id: str | None = None


def _respect_rate_limit() -> None:
    """Block (briefly) so consecutive calls stay <= 1 req/s, per OSM policy."""

    global _last_call_monotonic
    with _rate_lock:
        elapsed = time.monotonic() - _last_call_monotonic
        wait = _MIN_INTERVAL_SECONDS - elapsed
        if wait > 0:
            time.sleep(wait)
        _last_call_monotonic = time.monotonic()


def geocode(
    query: str,
    settings: Settings,
    *,
    city: str = "Lugano",
    country: str = "ch",
) -> GeoResult | None:
    """Resolve a free-text ``query`` to coordinates via Nominatim ``/search``.

    Sends the required descriptive ``User-Agent`` header and restricts to ``country``.
    ``city`` biases the lookup when the query lacks locality context. Returns ``None``
    on empty results or any network/parse error (never fabricates a location).
    """

    query = (query or "").strip()
    if not query:
        return None

    # Bias toward the launch city when the query doesn't already name a locality.
    q = query if city.lower() in query.lower() else f"{query}, {city}"

    _respect_rate_limit()
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            resp = client.get(
                f"{settings.nominatim_base_url}/search",
                params={
                    "q": q,
                    "format": "json",
                    "limit": 1,
                    "countrycodes": country,
                },
                # REQUIRED by OSM usage policy: identify the application.
                headers={"User-Agent": settings.nominatim_user_agent},
            )
            resp.raise_for_status()
            results = resp.json()
    except (httpx.HTTPError, ValueError) as exc:  # pragma: no cover - network
        logger.warning("Nominatim geocode failed for %r: %s", query, exc)
        return None

    if not results:
        logger.info("Nominatim returned no result for %r", query)
        return None

    top = results[0]
    try:
        return GeoResult(
            latitude=float(top["lat"]),
            longitude=float(top["lon"]),
            display_name=str(top.get("display_name", q)),
            osm_place_id=(
                str(top["place_id"]) if top.get("place_id") is not None else None
            ),
        )
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Nominatim result for %r was malformed: %s", query, exc)
        return None


def geocode_venue(venue: Venue, settings: Settings) -> Venue:
    """Return a copy of ``venue`` with coordinates filled in via Nominatim.

    No-op (returns ``venue`` unchanged) when it is already located, when geocoding
    fails, or when there is no result — so the registry pipeline is safe to run over a
    mix of located and un-located venues. ``Venue`` is frozen, so we ``model_copy``.
    """

    if venue.latitude is not None and venue.longitude is not None:
        return venue

    result = geocode(f"{venue.name} {venue.city or ''}".strip(), settings)
    if result is None:
        return venue

    return venue.model_copy(
        update={"latitude": result.latitude, "longitude": result.longitude}
    )
