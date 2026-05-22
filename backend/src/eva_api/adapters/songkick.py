"""Songkick API v3.0 source adapter (live music).

Normalizes the ``events.json`` feed into canonical ``Event`` records. Every event keeps
an ``EventSource`` pointing at its Songkick ``uri`` (the public event page) per the
source-link invariant. A small in-process TTL cache mirrors the Ticketmaster adapter.

Endpoint / params (Songkick API v3.0):

* ``GET https://api.songkick.com/api/3.0/events.json``
* Auth: ``apikey={key}`` query param.
* Geo: ``location=geo:{lat},{lon}``.
* Response: ``resultsPage.results.event[]``.

ACCESS CAVEAT: Songkick's public API is **largely partner-gated** as of 2026 — new API
keys are issued under a partnership agreement (and a license fee), so this adapter may
return nothing / 401 without a partner key. It is built and fixture-tested regardless so
it is ready the moment a key is granted; the registry only activates it when
``settings.songkick_api_key`` is set.

Songkick events are live-music listings: mapped to MUSIC, except festival-typed entries
which map to FESTIVALS.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

import httpx
from pydantic import HttpUrl, TypeAdapter

from eva_api.adapters._songkick_raw import SKEvent, SKResponse
from eva_api.adapters.base import SourceAdapter
from eva_api.models import Event, EventCategory, EventSource, EventStatus, Venue

logger = logging.getLogger(__name__)

_HTTP_URL = TypeAdapter(HttpUrl)

_BASE_URL = "https://api.songkick.com/api/3.0/events.json"
_TIMEOUT_SECONDS = 10.0
_CACHE_TTL_SECONDS = 300.0


def _map_category(event: SKEvent) -> EventCategory:
    if event.type and event.type.strip().lower() == "festival":
        return EventCategory.FESTIVALS
    return EventCategory.MUSIC


def _map_status(event: SKEvent) -> EventStatus:
    code = (event.status or "").strip().lower()
    if code == "cancelled":
        return EventStatus.CANCELLED
    if code == "postponed":
        return EventStatus.POSTPONED
    return EventStatus.SCHEDULED


def _parse_start(event: SKEvent) -> datetime | None:
    start = event.start
    if start is None:
        return None
    if start.datetime:
        try:
            parsed = datetime.fromisoformat(start.datetime.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        except ValueError:
            pass
    if start.date:
        try:
            day = datetime.fromisoformat(start.date)
            return day.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def _build_venue(event: SKEvent) -> Venue:
    sk_venue = event.venue
    name = (sk_venue.displayName if sk_venue and sk_venue.displayName else None) or "Unknown venue"
    city = None
    if sk_venue and sk_venue.metroArea and sk_venue.metroArea.displayName:
        city = sk_venue.metroArea.displayName

    latitude: float | None = None
    longitude: float | None = None
    if sk_venue:
        try:
            if sk_venue.lat is not None:
                latitude = float(sk_venue.lat)
            if sk_venue.lng is not None:
                longitude = float(sk_venue.lng)
        except (TypeError, ValueError):
            latitude = longitude = None

    return Venue(
        name=name,
        place_id=None,  # Songkick venue ids aren't Google Places ids; geocode later.
        latitude=latitude,
        longitude=longitude,
        city=city,
    )


def _normalize(event: SKEvent) -> Event | None:
    """Best-effort normalize one raw event; return ``None`` if a hard requirement is
    missing (no title, no usable start, or no source URI)."""
    if not event.displayName or not event.uri:
        return None
    starts_at = _parse_start(event)
    if starts_at is None:
        return None

    return Event(
        title=event.displayName,
        category=_map_category(event),
        starts_at=starts_at,
        venue=_build_venue(event),
        status=_map_status(event),
        sources=[EventSource(name="songkick", url=_HTTP_URL.validate_python(event.uri))],
    )


class SongkickAdapter(SourceAdapter):
    """Reads the Songkick v3.0 events feed (partner-gated — see module docstring)."""

    name = "songkick"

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
            logger.debug("songkick cache hit for %s", cache_key)
            return cached[1]

        params = {
            "apikey": self._api_key,
            "location": f"geo:{latitude},{longitude}",
        }

        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            response = await client.get(_BASE_URL, params=params)
            response.raise_for_status()
            payload = response.json()

        parsed = SKResponse.model_validate(payload)
        raw_events = (
            parsed.resultsPage.results.event
            if parsed.resultsPage and parsed.resultsPage.results
            else []
        )

        events: list[Event] = []
        for raw in raw_events:
            try:
                normalized = _normalize(raw)
            except Exception:  # noqa: BLE001 — one bad event must not abort ingestion.
                logger.warning("songkick: skipping unparseable event %s", raw.id)
                continue
            if normalized is None:
                logger.debug("songkick: skipping incomplete event %s", raw.id)
                continue
            events.append(normalized)

        self._cache[cache_key] = (now + _CACHE_TTL_SECONDS, events)
        logger.info("songkick: normalized %d/%d events", len(events), len(raw_events))
        return events
