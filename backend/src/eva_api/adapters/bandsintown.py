"""Bandsintown artist-events source adapter (live music).

Normalizes the Bandsintown artist-events feed into canonical ``Event`` records, each
keeping an ``EventSource`` pointing at the Bandsintown event ``url`` per the source-link
invariant.

Endpoint / params (Bandsintown public API):

* ``GET https://rest.bandsintown.com/artists/{artist}/events?app_id={app_id}``
* Auth: ``app_id`` query param.
* Returns a JSON **array** of events for that artist.

GEO CAVEAT: Bandsintown's public API is **artist-scoped** — there is no city-wide /
geo-radius discovery endpoint. You can only ask "where is artist X playing?", not "what's
on near Lugano?". So ``fetch()`` (a geo query) returns ``[]`` live: without an artist
watchlist there is nothing legitimate to request, and fabricating a city feed would
violate the never-invent-an-event principle. The normalizer (``_normalize`` /
``fetch_artist``) is fully implemented and fixture-tested so that once a watchlist /
followed-artist source exists, this adapter slots straight in.

Bandsintown is live-music only -> mapped to MUSIC. ``offers[].status == "sold out"``
maps to ``SOLD_OUT``.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

import httpx
from pydantic import HttpUrl, TypeAdapter

from eva_api.adapters._bandsintown_raw import BITEvent
from eva_api.adapters.base import SourceAdapter
from eva_api.models import Event, EventCategory, EventSource, EventStatus, Venue

logger = logging.getLogger(__name__)

_HTTP_URL = TypeAdapter(HttpUrl)

_BASE_URL = "https://rest.bandsintown.com"
_TIMEOUT_SECONDS = 10.0
_CACHE_TTL_SECONDS = 300.0


def _map_status(event: BITEvent) -> EventStatus:
    for offer in event.offers:
        if offer.status and offer.status.strip().lower() in {"sold out", "sold_out"}:
            return EventStatus.SOLD_OUT
    return EventStatus.SCHEDULED


def _parse_start(event: BITEvent) -> datetime | None:
    if not event.datetime:
        return None
    try:
        parsed = datetime.fromisoformat(event.datetime.replace("Z", "+00:00"))
    except ValueError:
        return None
    # Bandsintown datetimes are venue-local without an offset; treat naive as UTC and let
    # downstream timezone resolution refine against the venue tz (same convention the
    # Ticketmaster adapter uses for date-only values).
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _to_float(value: str | float | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _build_venue(event: BITEvent) -> Venue:
    bit_venue = event.venue
    name = (bit_venue.name if bit_venue and bit_venue.name else None) or "Unknown venue"
    city = bit_venue.city if bit_venue else None
    latitude = _to_float(bit_venue.latitude) if bit_venue else None
    longitude = _to_float(bit_venue.longitude) if bit_venue else None

    return Venue(
        name=name,
        place_id=None,  # Bandsintown venue ids aren't Google Places ids; geocode later.
        latitude=latitude,
        longitude=longitude,
        city=city,
    )


def _normalize(event: BITEvent) -> Event | None:
    """Best-effort normalize one raw event; return ``None`` if a hard requirement is
    missing (no title, no usable start, or no source URL).

    Bandsintown often omits ``title``; when missing we fall back to the lineup
    (the headliner), which is a real fact from the record — never invented.
    """
    title = event.title or (event.lineup[0] if event.lineup else None)
    if not title or not event.url:
        return None
    starts_at = _parse_start(event)
    if starts_at is None:
        return None

    return Event(
        title=title,
        category=EventCategory.MUSIC,
        starts_at=starts_at,
        venue=_build_venue(event),
        status=_map_status(event),
        sources=[EventSource(name="bandsintown", url=_HTTP_URL.validate_python(event.url))],
    )


class BandsintownAdapter(SourceAdapter):
    """Reads Bandsintown artist-events (artist-scoped — see module docstring)."""

    name = "bandsintown"

    def __init__(self, app_id: str) -> None:
        self._app_id = app_id
        # key: artist -> (expires_at, events)
        self._cache: dict[str, tuple[float, list[Event]]] = {}

    async def fetch(
        self,
        *,
        latitude: float,
        longitude: float,
        radius_km: int,
        window_days: int,
    ) -> list[Event]:
        # Geo discovery is not possible on the public artist-scoped API (see docstring).
        # Returning [] is the correct, non-fabricating behaviour for a city-wide query.
        logger.debug(
            "bandsintown: geo fetch is a no-op (artist-scoped API); needs an artist watchlist"
        )
        return []

    async def fetch_artist(self, artist: str) -> list[Event]:
        """Fetch upcoming events for a single artist. This is the real, usable entrypoint;
        a future artist-watchlist source can fan ``fetch_artist`` across followed artists."""
        cached = self._cache.get(artist)
        now = time.monotonic()
        if cached is not None and cached[0] > now:
            logger.debug("bandsintown cache hit for artist %s", artist)
            return cached[1]

        url = f"{_BASE_URL}/artists/{artist}/events"
        params = {"app_id": self._app_id}

        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()

        # The artist-events endpoint returns a bare JSON array.
        raw_items = payload if isinstance(payload, list) else []
        raw_events = [BITEvent.model_validate(item) for item in raw_items]

        events: list[Event] = []
        for raw in raw_events:
            try:
                normalized = _normalize(raw)
            except Exception:  # noqa: BLE001 — one bad event must not abort ingestion.
                logger.warning("bandsintown: skipping unparseable event %s", raw.id)
                continue
            if normalized is None:
                logger.debug("bandsintown: skipping incomplete event %s", raw.id)
                continue
            events.append(normalized)

        self._cache[artist] = (now + _CACHE_TTL_SECONDS, events)
        logger.info(
            "bandsintown: normalized %d/%d events for %s", len(events), len(raw_events), artist
        )
        return events
