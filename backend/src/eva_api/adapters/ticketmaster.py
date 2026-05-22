"""Ticketmaster Discovery v2 source adapter.

Normalizes the ``events.json`` feed into canonical ``Event`` records. Respects the free
tier (~5 req/s, ~5k/day) with a small in-process TTL cache so repeated shortlist requests
don't hammer the API. Per the source-link invariant, every emitted event carries an
``EventSource`` pointing back at the Ticketmaster event URL.

Geo filtering uses the documented ``latlong`` + ``radius`` + ``unit`` params (confirmed
against the Discovery API docs; ``latlong`` is documented though Ticketmaster now suggests
``geoPoint`` — kept here per the integration contract).
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

import httpx
from pydantic import HttpUrl, TypeAdapter

from eva_api.adapters._ticketmaster_raw import TMEvent, TMResponse
from eva_api.adapters.base import SourceAdapter
from eva_api.models import Event, EventCategory, EventSource, EventStatus, Venue

logger = logging.getLogger(__name__)

_HTTP_URL = TypeAdapter(HttpUrl)

_BASE_URL = "https://app.ticketmaster.com/discovery/v2/events.json"
_TIMEOUT_SECONDS = 10.0
_PAGE_SIZE = 50
_CACHE_TTL_SECONDS = 300.0

# Ticketmaster classification "segment" name -> canonical category. Anything unmapped
# falls back to COMMUNITY (a real, non-fabricating default — never guesses facts).
_SEGMENT_TO_CATEGORY: dict[str, EventCategory] = {
    "music": EventCategory.MUSIC,
    "sports": EventCategory.SPORTS,
    "arts & theatre": EventCategory.THEATRE,
    "arts and theatre": EventCategory.THEATRE,
    "film": EventCategory.ART,
    "miscellaneous": EventCategory.COMMUNITY,
}


def _map_category(event: TMEvent) -> EventCategory:
    for classification in event.classifications:
        if classification.segment and classification.segment.name:
            mapped = _SEGMENT_TO_CATEGORY.get(classification.segment.name.strip().lower())
            if mapped is not None:
                return mapped
    return EventCategory.COMMUNITY


def _map_status(event: TMEvent) -> EventStatus:
    code = event.dates.status.code if event.dates and event.dates.status else None
    if code and code.strip().lower() == "cancelled":
        return EventStatus.CANCELLED
    # "offsale" and everything else stay SCHEDULED; sold-out/postponed aren't reliably
    # distinguishable from this feed, so we don't over-claim a lifecycle state.
    return EventStatus.SCHEDULED


def _parse_start(event: TMEvent) -> datetime | None:
    start = event.dates.start if event.dates else None
    if start is None:
        return None
    if start.date_time:
        try:
            return datetime.fromisoformat(start.date_time.replace("Z", "+00:00"))
        except ValueError:
            pass
    if start.local_date:
        try:
            day = datetime.fromisoformat(start.local_date)
            return day.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def _build_venue(event: TMEvent) -> Venue:
    tm_venue = None
    if event.embedded and event.embedded.venues:
        tm_venue = event.embedded.venues[0]

    name = (tm_venue.name if tm_venue and tm_venue.name else None) or "Unknown venue"
    city = tm_venue.city.name if tm_venue and tm_venue.city else None

    latitude: float | None = None
    longitude: float | None = None
    if tm_venue and tm_venue.location:
        try:
            if tm_venue.location.latitude is not None:
                latitude = float(tm_venue.location.latitude)
            if tm_venue.location.longitude is not None:
                longitude = float(tm_venue.location.longitude)
        except (TypeError, ValueError):
            latitude = longitude = None

    return Venue(
        name=name,
        place_id=None,  # Ticketmaster venue ids aren't Google Places ids; geocode later.
        latitude=latitude,
        longitude=longitude,
        city=city,
    )


def _first_image_url(event: TMEvent) -> str | None:
    for image in event.images:
        if image.url:
            return image.url
    return None


def _normalize(event: TMEvent) -> Event | None:
    """Best-effort normalize one raw event; return ``None`` if a hard requirement is
    missing (no title, no usable start time, or no source URL)."""
    if not event.name or not event.url:
        return None
    starts_at = _parse_start(event)
    if starts_at is None:
        return None

    raw_image = _first_image_url(event)
    image_url = _HTTP_URL.validate_python(raw_image) if raw_image else None

    return Event(
        title=event.name,
        category=_map_category(event),
        starts_at=starts_at,
        venue=_build_venue(event),
        status=_map_status(event),
        image_url=image_url,
        sources=[EventSource(name="ticketmaster", url=_HTTP_URL.validate_python(event.url))],
    )


class TicketmasterAdapter(SourceAdapter):
    """Reads the Ticketmaster Discovery v2 events feed."""

    name = "ticketmaster"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        # key: (round(lat,4), round(lon,4), radius_km) -> (expires_at, events)
        self._cache: dict[tuple[float, float, int], tuple[float, list[Event]]] = {}

    async def fetch(
        self,
        *,
        latitude: float,
        longitude: float,
        radius_km: int,
        window_days: int,
    ) -> list[Event]:
        cache_key = (round(latitude, 4), round(longitude, 4), radius_km)
        cached = self._cache.get(cache_key)
        now = time.monotonic()
        if cached is not None and cached[0] > now:
            logger.debug("ticketmaster cache hit for %s", cache_key)
            return cached[1]

        params = {
            "apikey": self._api_key,
            "latlong": f"{latitude},{longitude}",
            "radius": str(radius_km),
            "unit": "km",
            "size": str(_PAGE_SIZE),
            "sort": "date,asc",
            "startDateTime": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            response = await client.get(_BASE_URL, params=params)
            response.raise_for_status()
            payload = response.json()

        parsed = TMResponse.model_validate(payload)
        raw_events = parsed.embedded.events if parsed.embedded else []

        events: list[Event] = []
        for raw in raw_events:
            try:
                normalized = _normalize(raw)
            except Exception:  # noqa: BLE001 — one bad event must not abort ingestion.
                logger.warning("ticketmaster: skipping unparseable event %s", raw.id)
                continue
            if normalized is None:
                logger.debug("ticketmaster: skipping incomplete event %s", raw.id)
                continue
            events.append(normalized)

        self._cache[cache_key] = (now + _CACHE_TTL_SECONDS, events)
        logger.info("ticketmaster: normalized %d/%d events", len(events), len(raw_events))
        return events
