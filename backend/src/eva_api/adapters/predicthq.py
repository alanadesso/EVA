"""PredictHQ Events API source adapter.

Normalizes the ``/v1/events/`` feed into canonical ``Event`` records. PredictHQ is a
real, geo-queryable events API (good for cold-start density + dedup priors per CLAUDE.md).
A small in-process TTL cache mirrors the Ticketmaster adapter so repeated shortlist
requests don't re-hit the API.

Confirmed against the PredictHQ docs (docs.predicthq.com/api/events):

* ``GET https://api.predicthq.com/v1/events/``
* Auth: ``Authorization: Bearer {token}`` header.
* Geo: ``within={radius}km@{lat},{lon}``.
* Date window: ``active.gte`` / ``active.lte`` (``YYYY-MM-DD``).
* ``limit`` for page size.

PredictHQ does not expose a public per-event ticket/source URL, so — to satisfy the
*source-link everything* invariant without fabricating a link — we point each event's
``EventSource`` at its canonical PredictHQ event page (``/v1/events/{id}/``), the real
record the facts came from.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import HttpUrl, TypeAdapter

from eva_api.adapters._predicthq_raw import PHQEvent, PHQResponse
from eva_api.adapters.base import SourceAdapter
from eva_api.models import Event, EventCategory, EventSource, EventStatus, Venue

logger = logging.getLogger(__name__)

_HTTP_URL = TypeAdapter(HttpUrl)

_BASE_URL = "https://api.predicthq.com/v1/events/"
_EVENT_URL_PREFIX = "https://api.predicthq.com/v1/events/"
_TIMEOUT_SECONDS = 10.0
_PAGE_SIZE = 100
_CACHE_TTL_SECONDS = 300.0

# PredictHQ category -> canonical category. Anything unmapped falls back to COMMUNITY
# (a real, non-fabricating default — never guesses facts).
_CATEGORY_MAP: dict[str, EventCategory] = {
    "concerts": EventCategory.MUSIC,
    "performing-arts": EventCategory.THEATRE,
    "sports": EventCategory.SPORTS,
    "festivals": EventCategory.FESTIVALS,
    "community": EventCategory.COMMUNITY,
    "expos": EventCategory.CONFERENCES,
    "conferences": EventCategory.CONFERENCES,
    "academic": EventCategory.CONFERENCES,
}


def _map_category(event: PHQEvent) -> EventCategory:
    if event.category:
        mapped = _CATEGORY_MAP.get(event.category.strip().lower())
        if mapped is not None:
            return mapped
    return EventCategory.COMMUNITY


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _build_venue(event: PHQEvent) -> Venue:
    name: str | None = None
    for entity in event.entities:
        if entity.type and entity.type.strip().lower() == "venue" and entity.name:
            name = entity.name
            break
    if name is None:
        # Fall back to the first named entity, else a non-fabricating placeholder.
        for entity in event.entities:
            if entity.name:
                name = entity.name
                break

    latitude: float | None = None
    longitude: float | None = None
    coords = event.geo.geometry.coordinates if event.geo and event.geo.geometry else None
    if coords and len(coords) >= 2:
        try:
            # GeoJSON order is [lon, lat].
            longitude = float(coords[0])
            latitude = float(coords[1])
        except (TypeError, ValueError):
            latitude = longitude = None

    return Venue(
        name=name or "Unknown venue",
        place_id=None,  # PredictHQ has no Google Places id; geocode later.
        latitude=latitude,
        longitude=longitude,
        city=None,
    )


def _normalize(event: PHQEvent) -> Event | None:
    """Best-effort normalize one raw event; return ``None`` if a hard requirement is
    missing (no title or no usable start time)."""
    if not event.title:
        return None
    starts_at = _parse_dt(event.start)
    if starts_at is None:
        return None
    ends_at = _parse_dt(event.end)
    if ends_at is not None and ends_at < starts_at:
        ends_at = None

    source_url = _HTTP_URL.validate_python(f"{_EVENT_URL_PREFIX}{event.id}/")

    return Event(
        title=event.title,
        category=_map_category(event),
        starts_at=starts_at,
        ends_at=ends_at,
        venue=_build_venue(event),
        status=EventStatus.SCHEDULED,
        sources=[EventSource(name="predicthq", url=source_url)],
    )


class PredictHQAdapter(SourceAdapter):
    """Reads the PredictHQ ``/v1/events/`` feed."""

    name = "predicthq"

    def __init__(self, token: str) -> None:
        self._token = token
        # key: (round(lat,4), round(lon,4), radius_km, window_days) -> (expires_at, events)
        self._cache: dict[tuple[float, float, int, int], tuple[float, list[Event]]] = {}

    async def fetch(
        self,
        *,
        latitude: float,
        longitude: float,
        radius_km: int,
        window_days: int,
    ) -> list[Event]:
        cache_key = (round(latitude, 4), round(longitude, 4), radius_km, window_days)
        cached = self._cache.get(cache_key)
        now = time.monotonic()
        if cached is not None and cached[0] > now:
            logger.debug("predicthq cache hit for %s", cache_key)
            return cached[1]

        today = datetime.now(UTC).date()
        params = {
            "within": f"{radius_km}km@{latitude},{longitude}",
            "active.gte": today.isoformat(),
            "active.lte": (today + timedelta(days=window_days)).isoformat(),
            "limit": str(_PAGE_SIZE),
            "sort": "start",
        }
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}

        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            response = await client.get(_BASE_URL, params=params, headers=headers)
            response.raise_for_status()
            payload = response.json()

        parsed = PHQResponse.model_validate(payload)

        events: list[Event] = []
        for raw in parsed.results:
            try:
                normalized = _normalize(raw)
            except Exception:  # noqa: BLE001 — one bad event must not abort ingestion.
                logger.warning("predicthq: skipping unparseable event %s", raw.id)
                continue
            if normalized is None:
                logger.debug("predicthq: skipping incomplete event %s", raw.id)
                continue
            events.append(normalized)

        self._cache[cache_key] = (now + _CACHE_TTL_SECONDS, events)
        logger.info("predicthq: normalized %d/%d events", len(events), len(parsed.results))
        return events
