"""Eventbrite source adapter — organization-scoped (authorized-only).

Eventbrite's **public event search** (``/events/search/``) was deprecated in 2020 and the
only legitimate read path today is the org-scoped endpoint
``GET /v3/organizations/{organization_id}/events/`` with the organizer's OAuth token. This
mirrors the IG/FB "authorized-only" stance in CLAUDE.md: an organizer connects their org,
their events ingest; we never scrape Eventbrite.

Live contract:

* ``GET https://www.eventbriteapi.com/v3/organizations/{org_id}/events/``
  with ``expand=venue,category`` so venue and category come inline (no second call).
* Auth: ``Authorization: Bearer {oauth_token}``.
* Date window: ``start_date.range_start`` / ``start_date.range_end`` (ISO-8601, UTC).
* Pagination: ``continuation`` token; we follow up to a small page cap (the typical org
  has tens, not thousands, of upcoming events).

Because the endpoint is org-scoped, the ``latitude/longitude/radius_km`` arguments are
treated as a **post-filter**: an event is dropped if its venue has coords more than
``radius_km`` outside the requested point. Events with no venue coords are kept (graceful
degradation — better to surface an un-geocoded event than to silently drop it).
"""

from __future__ import annotations

import logging
import math
import time
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import HttpUrl, TypeAdapter

from eva_api.adapters._eventbrite_raw import EBEvent, EBEventsResponse, EBVenue
from eva_api.adapters.base import SourceAdapter
from eva_api.models import Event, EventCategory, EventSource, EventStatus, Venue

logger = logging.getLogger(__name__)

_HTTP_URL = TypeAdapter(HttpUrl)

_BASE_URL = "https://www.eventbriteapi.com/v3"
_TIMEOUT_SECONDS = 15.0
_CACHE_TTL_SECONDS = 300.0
_MAX_PAGES = 10  # safety cap; an org with > 10 pages of upcoming events is unusual.

# Eventbrite top-level category ids → canonical EventCategory. Source:
# https://www.eventbrite.com/platform/api#/reference/category
_CATEGORY_TO_EVENT: dict[str, EventCategory] = {
    "101": EventCategory.CONFERENCES,  # Business & Professional
    "102": EventCategory.CONFERENCES,  # Science & Tech
    "103": EventCategory.MUSIC,
    "104": EventCategory.ART,  # Film, Media & Entertainment
    "105": EventCategory.THEATRE,  # Performing & Visual Arts
    "106": EventCategory.COMMUNITY,  # Fashion — no closer canonical category
    "107": EventCategory.COMMUNITY,  # Health
    "108": EventCategory.SPORTS,
    "109": EventCategory.COMMUNITY,  # Travel & Outdoor
    "110": EventCategory.FOOD_WINE,
    "111": EventCategory.CIVIC,  # Charity & Causes
    "112": EventCategory.CIVIC,  # Government & Politics
    "113": EventCategory.COMMUNITY,
    "114": EventCategory.CIVIC,  # Religion & Spirituality
    "115": EventCategory.FAMILY,
    "116": EventCategory.FESTIVALS,  # Seasonal & Holiday
    "117": EventCategory.COMMUNITY,  # Home & Lifestyle
    "118": EventCategory.CONFERENCES,  # Auto, Boat & Air → trade-show style
    "119": EventCategory.NIGHTLIFE,  # Hobbies & Special Interest
    "120": EventCategory.CONFERENCES,  # School Activities
    "199": EventCategory.COMMUNITY,  # Other
}


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _parse_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _map_status(event: EBEvent) -> EventStatus:
    code = (event.status or "").strip().lower()
    if code in {"canceled", "cancelled"}:
        return EventStatus.CANCELLED
    return EventStatus.SCHEDULED


def _map_category(event: EBEvent) -> EventCategory:
    category_id = (event.category.id if event.category else None) or event.category_id
    if category_id is None:
        return EventCategory.COMMUNITY
    return _CATEGORY_TO_EVENT.get(category_id, EventCategory.COMMUNITY)


def _build_venue(raw: EBVenue | None) -> Venue:
    if raw is None or not (raw.name and raw.name.strip()):
        return Venue(name="Unknown venue")
    address = raw.address
    return Venue(
        name=raw.name,
        city=address.city if address else None,
        latitude=_parse_float(address.latitude) if address else None,
        longitude=_parse_float(address.longitude) if address else None,
    )


def _normalise(event: EBEvent) -> Event | None:
    """Project a raw Eventbrite event to a canonical ``Event`` or skip it."""
    title = (event.name.text if event.name else None) or None
    if not title or not event.url:
        return None
    starts_at = _parse_dt(event.start.utc if event.start else None)
    if starts_at is None:
        return None
    ends_at = _parse_dt(event.end.utc if event.end else None)
    if ends_at is not None and ends_at < starts_at:
        ends_at = None

    image_url: HttpUrl | None = None
    if event.logo and event.logo.url:
        try:
            image_url = _HTTP_URL.validate_python(event.logo.url)
        except Exception:  # noqa: BLE001 — a bad image URL must not lose the event.
            image_url = None

    description = event.description.text if event.description else None

    return Event(
        title=title.strip(),
        description=description,
        category=_map_category(event),
        starts_at=starts_at,
        ends_at=ends_at,
        venue=_build_venue(event.venue),
        status=_map_status(event),
        image_url=image_url,
        sources=[EventSource(name="eventbrite", url=_HTTP_URL.validate_python(event.url))],
    )


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km between two lat/lon points."""
    earth_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * earth_km * math.asin(math.sqrt(a))


class EventbriteAdapter(SourceAdapter):
    """Reads an authorized Eventbrite organization's upcoming events (CLAUDE.md authorized-only)."""

    name = "eventbrite"

    def __init__(self, oauth_token: str, organization_id: str) -> None:
        self._oauth_token = oauth_token
        self._organization_id = organization_id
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
            logger.debug("eventbrite cache hit for %s", cache_key)
            return cached[1]

        # The endpoint is org-scoped, so geo is a post-filter (see module docstring).
        today = datetime.now(UTC)
        params: dict[str, str] = {
            "expand": "venue,category",
            "status": "live",
            "order_by": "start_asc",
            "start_date.range_start": today.replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z"),
            "start_date.range_end": (today + timedelta(days=window_days))
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z"),
        }
        headers = {
            "Authorization": f"Bearer {self._oauth_token}",
            "Accept": "application/json",
        }
        url = f"{_BASE_URL}/organizations/{self._organization_id}/events/"

        raw_events: list[EBEvent] = []
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            for _ in range(_MAX_PAGES):
                response = await client.get(url, params=params, headers=headers)
                response.raise_for_status()
                page = EBEventsResponse.model_validate(response.json())
                raw_events.extend(page.events)
                if not (page.pagination and page.pagination.has_more_items):
                    break
                token = page.pagination.continuation
                if not token:
                    break
                params = {"continuation": token, "expand": "venue,category"}

        events: list[Event] = []
        for raw in raw_events:
            try:
                normalised = _normalise(raw)
            except Exception:  # noqa: BLE001 — one bad event must not abort ingestion.
                logger.warning("eventbrite: skipping unparseable event %s", raw.id)
                continue
            if normalised is None:
                logger.debug("eventbrite: skipping incomplete event %s", raw.id)
                continue
            # Geo post-filter: drop events with coords clearly outside the radius. Events
            # without coords are kept (could be online or under-geocoded).
            v = normalised.venue
            if (
                v.latitude is not None
                and v.longitude is not None
                and _haversine_km(latitude, longitude, v.latitude, v.longitude) > radius_km
            ):
                continue
            events.append(normalised)

        self._cache[cache_key] = (now + _CACHE_TTL_SECONDS, events)
        logger.info(
            "eventbrite: normalised %d/%d events (org=%s)",
            len(events),
            len(raw_events),
            self._organization_id,
        )
        return events
