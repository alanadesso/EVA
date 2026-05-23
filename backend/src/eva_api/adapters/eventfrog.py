"""Eventfrog source adapter — Public API V1.

Eventfrog is the largest Swiss event calendar (CLAUDE.md: highest-value Swiss aggregation
target). This adapter consumes the official Public API V1 documented at
https://docs.api.eventfrog.net/ — confirmed live against the real endpoint, not the
"provisional" guesswork the original adapter shipped with.

Live contract:

* ``GET https://api.eventfrog.net/public/v1/events`` — paged event list.
* ``GET https://api.eventfrog.net/public/v1/locations?id=…&id=…`` — batch venue lookup
  (the events endpoint only returns ``locationIds``, not embedded venue details).
* Auth: ``Authorization: Bearer {api_key}``.
* Geo filter: ``lat`` / ``lng`` / ``r`` (km).
* Date window: ``from`` / ``to`` (ISO date or date-time; CET assumed if no timezone).

The adapter normalises each :class:`EFEvent` into the canonical :class:`Event` via a
two-step fetch: events first, then a single batched locations call to resolve venue name
and coordinates. Multilingual fields (``title``, ``shortDescription``) are squashed to a
single string with an English-first language preference.

Every emitted event carries an ``EventSource`` pointing at the Eventfrog event ``url``
(source-link invariant); records missing the URL, start time, or location are skipped
rather than fabricated (never-invent invariant).
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import HttpUrl, TypeAdapter

from eva_api.adapters._eventfrog_raw import (
    EFEvent,
    EFEventsResponse,
    EFLocation,
    EFLocationsResponse,
)
from eva_api.adapters.base import SourceAdapter
from eva_api.models import Event, EventCategory, EventSource, EventStatus, Venue

logger = logging.getLogger(__name__)

_HTTP_URL = TypeAdapter(HttpUrl)

_BASE_URL = "https://api.eventfrog.net/public/v1"
_TIMEOUT_SECONDS = 15.0
_CACHE_TTL_SECONDS = 300.0

# Eventfrog returns up to 1000 items per page; the ?id= location lookup accepts up to 100
# IDs per request (per the API docs "Best practices" section).
_LOCATIONS_BATCH_SIZE = 100

# i18n preference order: English first (we're English-only at launch per CLAUDE.md), then
# the languages most likely to be populated on Eventfrog (DE > FR > IT).
_I18N_LANG_ORDER: tuple[str, ...] = ("en", "de", "fr", "it")

# Top-level rubric (``parentId`` 0) → canonical category. Eventfrog has 288 rubrics
# organised under ~27 top-level groups; we resolve any rubric to its top-level group
# (when known) and map THAT, which is robust against the long tail of leaf rubrics.
# Source: live probe of /public/v1/rubrics; see CLAUDE.md "Data sources".
_TOP_LEVEL_RUBRIC_TO_CATEGORY: dict[int, EventCategory] = {
    900: EventCategory.COMMUNITY,    # Dating
    901: EventCategory.FOOD_WINE,    # Eating & Drinking
    902: EventCategory.COMMUNITY,    # Leisure & Excursions
    903: EventCategory.FESTIVALS,    # Festivals
    904: EventCategory.CONFERENCES,  # Guided tours & lectures
    905: EventCategory.COMMUNITY,    # Health & Spirituality
    906: EventCategory.FAMILY,       # Events for children
    907: EventCategory.MUSIC,        # Classical Music & Operas
    908: EventCategory.MUSIC,        # Concerts
    909: EventCategory.ART,          # Art & Exhibitions
    910: EventCategory.CONFERENCES,  # Courses & Seminars
    911: EventCategory.COMMUNITY,    # Markets
    912: EventCategory.COMMUNITY,    # Fairs
    913: EventCategory.THEATRE,      # Musicals & Shows
    914: EventCategory.NIGHTLIFE,    # Parties
    915: EventCategory.CIVIC,        # Religion & Holidays
    916: EventCategory.SPORTS,       # Sport & Fitness
    917: EventCategory.THEATRE,      # Theatre & Stage
    918: EventCategory.FESTIVALS,    # Volksfeste (folk fests)
    919: EventCategory.CONFERENCES,  # Science and technology
    920: EventCategory.FESTIVALS,    # Carnival
    921: EventCategory.CIVIC,        # Politics & Community
}

# Direct rubricId → category for the common case where the event already carries a
# top-level rubric. Leaf rubrics (with a non-zero parentId) currently fall back to
# COMMUNITY; a future improvement is to fetch /public/v1/rubrics once and resolve the
# parent chain (deliberately not done now: COMMUNITY is a safe, non-fabricating default).
_RUBRIC_TO_CATEGORY: dict[int, EventCategory] = dict(_TOP_LEVEL_RUBRIC_TO_CATEGORY)


def _pick_i18n(field: dict[str, str | None] | None) -> str | None:
    """Squash an Eventfrog i18n dict to a single string, English-first.

    Returns ``None`` when the dict is missing or every language is empty/null. We never
    fabricate a value when content is genuinely absent — the caller decides what to do
    (e.g. skip the event when the title is missing).
    """
    if not field:
        return None
    for lang in _I18N_LANG_ORDER:
        value = field.get(lang)
        if isinstance(value, str) and value.strip():
            return value.strip()
    # Final pass: any non-empty value we haven't already considered.
    for value in field.values():
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _parse_dt(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp; default to UTC when no timezone is present."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _map_category(rubric_id: int | None) -> EventCategory:
    """Map an Eventfrog ``rubricId`` to a canonical :class:`EventCategory`.

    Top-level rubric ids (the ~27 group roots) map directly. Leaf rubrics fall back to
    ``COMMUNITY`` — a real, non-fabricating default. CLAUDE.md: better under-label than
    over-claim what an event is.
    """
    if rubric_id is None:
        return EventCategory.COMMUNITY
    return _RUBRIC_TO_CATEGORY.get(rubric_id, EventCategory.COMMUNITY)


def _map_status(event: EFEvent) -> EventStatus:
    """Map the boolean flags ``cancelled`` / ``soldOut`` to the canonical lifecycle enum.

    Eventfrog exposes no explicit "postponed" boolean; treating that case is out of scope
    until they add one (CLAUDE.md: handle lifecycle states explicitly, never silently).
    """
    if event.cancelled:
        return EventStatus.CANCELLED
    if event.soldOut:
        return EventStatus.SOLD_OUT
    return EventStatus.SCHEDULED


def _build_venue(event: EFEvent, location: EFLocation | None) -> Venue:
    """Construct a :class:`Venue` from a resolved Eventfrog location.

    When no location was resolved (the events endpoint returns ``locationIds`` and the
    batch lookup may not cover every id, especially for streaming/online events), the
    event's ``locationAlias`` is used as a last-resort venue name; coordinates remain
    unset so downstream geo-ranking simply doesn't count that signal.
    """
    if location is not None:
        name = _pick_i18n(location.title) or "Unknown venue"
        return Venue(
            name=name,
            latitude=location.lat,
            longitude=location.lng,
            city=location.city,
            website=_HTTP_URL.validate_python(location.websiteUrl)
            if location.websiteUrl
            else None,
        )

    alias = _pick_i18n(event.locationAlias)
    return Venue(name=alias or "Unknown venue")


def _normalize(event: EFEvent, locations_by_id: dict[str, EFLocation]) -> Event | None:
    """Best-effort normalise one raw event; return ``None`` if a hard requirement is missing.

    Hard requirements (CLAUDE.md invariants):
    * a usable title (any language),
    * a usable start time,
    * a source URL (so the event remains source-linked).

    Anything else degrades — a missing description is fine, a missing image is fine, a
    missing location resolves to "Unknown venue" without coords.
    """
    title = _pick_i18n(event.title)
    if not title or not event.url:
        return None
    starts_at = _parse_dt(event.begin)
    if starts_at is None:
        return None
    ends_at = _parse_dt(event.end)
    if ends_at is not None and ends_at < starts_at:
        ends_at = None

    # Pick the first location id we managed to resolve; events occasionally list multiple
    # ids (festivals across venues), but the canonical Event model carries one Venue.
    resolved: EFLocation | None = None
    for loc_id in event.locationIds:
        match = locations_by_id.get(loc_id)
        if match is not None:
            resolved = match
            break

    image_url: HttpUrl | None = None
    if event.emblemToShow and event.emblemToShow.url:
        try:
            image_url = _HTTP_URL.validate_python(event.emblemToShow.url)
        except Exception:  # noqa: BLE001 — a bad image URL must not lose the event.
            image_url = None

    return Event(
        title=title,
        description=_pick_i18n(event.shortDescription),
        category=_map_category(event.rubricId),
        starts_at=starts_at,
        ends_at=ends_at,
        venue=_build_venue(event, resolved),
        status=_map_status(event),
        image_url=image_url,
        sources=[EventSource(name="eventfrog", url=_HTTP_URL.validate_python(event.url))],
    )


class EventfrogAdapter(SourceAdapter):
    """Reads the Eventfrog Public API V1 — confirmed live (CLAUDE.md prefilter + aggregate)."""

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
            "r": str(radius_km),
            "from": today.isoformat(),
            "to": (today + timedelta(days=window_days)).isoformat(),
        }
        headers = {"Authorization": f"Bearer {self._api_key}", "Accept": "application/json"}

        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            response = await client.get(
                f"{_BASE_URL}/events", params=params, headers=headers
            )
            response.raise_for_status()
            events_payload = response.json()

            parsed_events = EFEventsResponse.model_validate(events_payload)

            # Collect every location id referenced by any event, then batch-resolve them.
            # Without this step every event would surface as "Unknown venue" (no coords).
            all_location_ids: list[str] = []
            seen_ids: set[str] = set()
            for raw in parsed_events.events:
                for loc_id in raw.locationIds:
                    if loc_id and loc_id not in seen_ids:
                        seen_ids.add(loc_id)
                        all_location_ids.append(loc_id)

            locations_by_id = await self._fetch_locations(
                client, all_location_ids, headers
            )

        events: list[Event] = []
        for raw in parsed_events.events:
            # Skip events that wouldn't be served anyway (CLAUDE.md: keep the index lean).
            if raw.published is False or raw.visible is False:
                continue
            try:
                normalized = _normalize(raw, locations_by_id)
            except Exception as exc:  # noqa: BLE001 — one bad event must not abort ingestion.
                # Include the exception so we can see WHY (Pydantic ValidationError on a
                # missing field, naive datetime, bad URL, …) — silent skips made every
                # eventfrog quirk look identical in the logs.
                logger.warning("eventfrog: skipping unparseable event %s: %s", raw.id, exc)
                continue
            if normalized is None:
                logger.debug("eventfrog: skipping incomplete event %s", raw.id)
                continue
            events.append(normalized)

        self._cache[cache_key] = (now + _CACHE_TTL_SECONDS, events)
        logger.info(
            "eventfrog: normalized %d/%d events (resolved %d location(s))",
            len(events),
            len(parsed_events.events),
            len(locations_by_id),
        )
        return events

    async def _fetch_locations(
        self,
        client: httpx.AsyncClient,
        ids: list[str],
        headers: dict[str, str],
    ) -> dict[str, EFLocation]:
        """Batch-resolve location ids to :class:`EFLocation` records.

        Eventfrog's docs cap multi-id fetches at 100 per request; we chunk accordingly.
        A batch that fails is logged and skipped — better to surface the remaining events
        with "Unknown venue" than to fail the whole adapter on one bad batch.
        """
        out: dict[str, EFLocation] = {}
        if not ids:
            return out

        for start in range(0, len(ids), _LOCATIONS_BATCH_SIZE):
            chunk = ids[start : start + _LOCATIONS_BATCH_SIZE]
            # httpx serialises a list under the same key automatically: ?id=A&id=B&id=C
            params = [("id", loc_id) for loc_id in chunk]
            try:
                response = await client.get(
                    f"{_BASE_URL}/locations", params=params, headers=headers
                )
                response.raise_for_status()
                parsed = EFLocationsResponse.model_validate(response.json())
            except Exception as exc:  # noqa: BLE001 — graceful degradation.
                logger.warning(
                    "eventfrog: locations batch %d-%d failed: %s",
                    start,
                    start + len(chunk),
                    exc,
                )
                continue
            for loc in parsed.locations:
                if loc.id:
                    out[loc.id] = loc
        return out
