"""Eventfrog source adapter (best-effort; partner-gated API).

Eventfrog is the largest Swiss event calendar and EVA's **highest-value** aggregation
target. However, as of 2026 Eventfrog does **not publish an open developer API**: data
access is gated behind an organizer/partner account and is not openly documented (the
public ``eventfrog.ch`` pages expose listings, not a documented REST contract).

CONSEQUENCE / LIMITATION: this adapter ships a *best-effort* normalizer against a plausible
JSON list shape (see ``_eventfrog_raw.py``) and is fully fixture-tested, but the live
endpoint, auth scheme, and geo/date parameter names below are **provisional** and must be
confirmed against the real partner spec before going live. The registry only activates the
adapter when ``settings.eventfrog_api_key`` is set, so it is inert until configured.

Provisional contract (to be confirmed with Eventfrog):

* ``GET https://api.eventfrog.ch/api/v1/events``
* Auth: ``Authorization: Bearer {api_key}``.
* Geo: ``lat`` / ``lng`` / ``radius`` (km).
* Date window: ``from`` / ``to`` (ISO dates).

Every emitted event still carries an ``EventSource`` pointing at the Eventfrog event
``link`` (source-link invariant); records missing title/start/link are skipped.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import HttpUrl, TypeAdapter

from eva_api.adapters._eventfrog_raw import EFEvent, EFResponse
from eva_api.adapters.base import SourceAdapter
from eva_api.models import Event, EventCategory, EventSource, EventStatus, Venue

logger = logging.getLogger(__name__)

_HTTP_URL = TypeAdapter(HttpUrl)

_BASE_URL = "https://api.eventfrog.ch/api/v1/events"
_TIMEOUT_SECONDS = 10.0
_CACHE_TTL_SECONDS = 300.0

# Eventfrog category labels (best-effort; lower-cased) -> canonical category. Unmapped
# falls back to COMMUNITY (a real, non-fabricating default).
_CATEGORY_MAP: dict[str, EventCategory] = {
    "music": EventCategory.MUSIC,
    "concert": EventCategory.MUSIC,
    "concerts": EventCategory.MUSIC,
    "theatre": EventCategory.THEATRE,
    "theater": EventCategory.THEATRE,
    "nightlife": EventCategory.NIGHTLIFE,
    "party": EventCategory.NIGHTLIFE,
    "food": EventCategory.FOOD_WINE,
    "food & wine": EventCategory.FOOD_WINE,
    "culinary": EventCategory.FOOD_WINE,
    "sports": EventCategory.SPORTS,
    "sport": EventCategory.SPORTS,
    "art": EventCategory.ART,
    "exhibition": EventCategory.ART,
    "family": EventCategory.FAMILY,
    "kids": EventCategory.FAMILY,
    "festival": EventCategory.FESTIVALS,
    "festivals": EventCategory.FESTIVALS,
    "community": EventCategory.COMMUNITY,
    "conference": EventCategory.CONFERENCES,
    "conferences": EventCategory.CONFERENCES,
    "seminar": EventCategory.CONFERENCES,
}


def _map_category(event: EFEvent) -> EventCategory:
    if event.category:
        mapped = _CATEGORY_MAP.get(event.category.strip().lower())
        if mapped is not None:
            return mapped
    return EventCategory.COMMUNITY


def _map_status(event: EFEvent) -> EventStatus:
    code = (event.status or "").strip().lower()
    if code in {"cancelled", "canceled"}:
        return EventStatus.CANCELLED
    if code == "postponed":
        return EventStatus.POSTPONED
    if code in {"sold out", "sold_out", "soldout"}:
        return EventStatus.SOLD_OUT
    return EventStatus.SCHEDULED


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _build_venue(event: EFEvent) -> Venue:
    loc = event.location
    name = (loc.name if loc and loc.name else None) or "Unknown venue"
    city = loc.city if loc else None
    latitude = loc.latitude if loc else None
    longitude = loc.longitude if loc else None

    return Venue(
        name=name,
        place_id=None,  # Eventfrog location ids aren't Google Places ids; geocode later.
        latitude=latitude,
        longitude=longitude,
        city=city,
    )


def _normalize(event: EFEvent) -> Event | None:
    """Best-effort normalize one raw event; return ``None`` if a hard requirement is
    missing (no title, no usable start, or no source link)."""
    if not event.title or not event.link:
        return None
    starts_at = _parse_dt(event.start)
    if starts_at is None:
        return None
    ends_at = _parse_dt(event.end)
    if ends_at is not None and ends_at < starts_at:
        ends_at = None

    image_url = _HTTP_URL.validate_python(event.image) if event.image else None

    return Event(
        title=event.title,
        category=_map_category(event),
        starts_at=starts_at,
        ends_at=ends_at,
        venue=_build_venue(event),
        status=_map_status(event),
        image_url=image_url,
        sources=[EventSource(name="eventfrog", url=_HTTP_URL.validate_python(event.link))],
    )


class EventfrogAdapter(SourceAdapter):
    """Reads the Eventfrog events feed (provisional/partner-gated — see module docstring)."""

    name = "eventfrog"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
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
            logger.debug("eventfrog cache hit for %s", cache_key)
            return cached[1]

        today = datetime.now(UTC).date()
        params = {
            "lat": str(latitude),
            "lng": str(longitude),
            "radius": str(radius_km),
            "from": today.isoformat(),
            "to": (today + timedelta(days=window_days)).isoformat(),
        }
        headers = {"Authorization": f"Bearer {self._api_key}", "Accept": "application/json"}

        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            response = await client.get(_BASE_URL, params=params, headers=headers)
            response.raise_for_status()
            payload = response.json()

        # Accept either {"events": [...]} or a bare top-level array.
        if isinstance(payload, list):
            parsed = EFResponse(events=[EFEvent.model_validate(item) for item in payload])
        else:
            parsed = EFResponse.model_validate(payload)

        events: list[Event] = []
        for raw in parsed.events:
            try:
                normalized = _normalize(raw)
            except Exception:  # noqa: BLE001 — one bad event must not abort ingestion.
                logger.warning("eventfrog: skipping unparseable event %s", raw.id)
                continue
            if normalized is None:
                logger.debug("eventfrog: skipping incomplete event %s", raw.id)
                continue
            events.append(normalized)

        self._cache[cache_key] = (now + _CACHE_TTL_SECONDS, events)
        logger.info("eventfrog: normalized %d/%d events", len(events), len(parsed.events))
        return events
