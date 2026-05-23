"""Shortlist endpoint: the aggregated, active-filtered set of real events.

Live path: aggregate across configured source adapters. On any failure (or when no source
is configured) fall back to the cold-start seed. Either way, only future/ongoing events
(the active index) are served.

When the optional ``q`` query param is provided, the free text is parsed into a typed
``EventQuery`` (AI Hub, with a deterministic heuristic fallback) and the active events are
**narrowed and ranked** to that intent before being returned. The AI only reorders real,
source-linked events — it never invents or strips attribution (CLAUDE.md).

Multi-city: when ``city`` is provided it resolves to a preset (lat/lon/radius/timezone)
which scopes both the live aggregation and the store-path filter (events whose
``venue.city`` matches the city's display name, case-insensitive). Raw ``lat``/``lon``/
``radius_km`` override the geo and bypass the city filter. Without any of these the
endpoint behaves exactly as before for backwards compatibility.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter

from eva_api.adapters.registry import active_adapters, aggregate
from eva_api.data.cities import get_city
from eva_api.data.seed import seed_events
from eva_api.dedup import dedupe
from eva_api.models import Event
from eva_api.query import parse_query
from eva_api.ranking import rank_events
from eva_api.ranking.ranker import semantic_rerank
from eva_api.schemas.shortlist import ShortlistResponse
from eva_api.settings import Settings, get_settings
from eva_api.store import StoreError, get_event_store

# Max wall-clock budget for the live aggregation pass triggered by ?q=.
# Source adapters fan out concurrently inside aggregate() already, but the slowest
# (Tavily / research extractor) can stall for tens of seconds. Cap the whole pass so
# /shortlist stays responsive — on timeout we just keep whatever the store returned.
_LIVE_SEARCH_TIMEOUT_S = 12.0

logger = logging.getLogger(__name__)

router = APIRouter(tags=["shortlist"])


def _scope_settings(
    settings: Settings,
    *,
    city: str | None,
    lat: float | None,
    lon: float | None,
    radius_km: int | None,
) -> tuple[Settings, str | None]:
    """Return ``(scoped_settings, city_display_name_or_None)``.

    Resolves the requested geographic scope:

    * Raw ``lat``/``lon``/``radius_km`` override everything (no city-name filter applied).
    * Otherwise a known ``city`` id maps to its preset; the display name is returned so
      the store path can filter events whose ``venue.city`` matches.
    * Unknown city ids or no params: settings unchanged.
    """
    if lat is not None and lon is not None:
        update: dict[str, float | int] = {
            "default_latitude": lat,
            "default_longitude": lon,
        }
        if radius_km is not None:
            update["default_radius_km"] = radius_km
        return settings.model_copy(update=update), None

    if city is not None:
        preset = get_city(city)
        if preset is not None:
            scoped = settings.model_copy(
                update={
                    "default_latitude": preset.latitude,
                    "default_longitude": preset.longitude,
                    "default_radius_km": radius_km or preset.radius_km,
                    "default_city": preset.id,
                }
            )
            return scoped, preset.name

    return settings, None


def _filter_by_city(events: list[Event], city_display_name: str | None) -> list[Event]:
    """Restrict events to those whose ``venue.city`` matches ``city_display_name``.

    Case-insensitive equality. Returns ``[]`` when nothing matches — callers handle the
    empty case (fall through to live aggregation or seed). The previous behaviour of
    returning the unfiltered list "for graceful degradation" leaked the wrong city's
    events: requesting ``/shortlist?city=basel`` against a Lugano-populated store
    would silently return Lugano events labelled as a Basel response.
    """
    if not city_display_name:
        return events
    needle = city_display_name.strip().lower()
    return [e for e in events if (e.venue.city or "").strip().lower() == needle]


async def _live_aggregate(settings: Settings) -> list[Event]:
    """Run the live source-adapter fan-out under a wall-clock budget. Never raises.

    Returns ``[]`` on timeout or any error so callers can fall back gracefully.
    """
    try:
        return await asyncio.wait_for(aggregate(settings), timeout=_LIVE_SEARCH_TIMEOUT_S)
    except TimeoutError:
        logger.warning(
            "shortlist: live aggregation exceeded %.1fs budget; returning empty",
            _LIVE_SEARCH_TIMEOUT_S,
        )
        return []
    except Exception:  # noqa: BLE001 — never fail the endpoint on aggregation errors.
        logger.exception("shortlist: live aggregation failed")
        return []


def _read_store(settings: Settings, *, city_display_name: str | None) -> list[Event] | None:
    """Best-effort store read. Returns ``None`` when the store is absent or errored,
    so callers can distinguish "empty store" from "no store at all"."""
    try:
        store = get_event_store(settings)
    except StoreError:
        logger.exception("shortlist: store init failed")
        return None
    if store is None:
        return None
    try:
        stored = [event for event in store.list_active_events() if event.is_active]
    except StoreError:
        logger.exception("shortlist: store read failed; falling back to live/seed")
        return None
    return _filter_by_city(stored, city_display_name)


async def _active_events(
    settings: Settings,
    *,
    city_display_name: str | None = None,
    force_live: bool = False,
) -> tuple[list[Event], Literal["store", "live", "store+live", "seed"]]:
    """Return the active-index events plus their source label.

    Default path (``force_live=False``): store FIRST (the normal cached path — events
    recently ingested into the configured store, served without hitting source adapters
    per request). Falls back to a live aggregation when the store is empty/unreachable,
    then to the cold-start seed. The active-index filter and the source-link invariant
    hold on every path.

    Search path (``force_live=True``): always run live aggregation IN ADDITION to the
    store, then union + dedupe. This is what makes ``/shortlist?q=...`` feel "alive" —
    Eventfrog / Tavily / research extractors actually run on demand instead of only
    being ingested ahead of time. Bounded by ``_LIVE_SEARCH_TIMEOUT_S`` so a slow
    adapter cannot stall the response; on timeout we still serve the store.
    """

    stored = _read_store(settings, city_display_name=city_display_name) or []

    if force_live:
        live_raw = await _live_aggregate(settings)
        live_active = _filter_by_city(
            [event for event in live_raw if event.is_active],
            city_display_name,
        )
        union = dedupe(stored + live_active)
        if union:
            logger.info(
                "shortlist: search union — %d stored + %d live -> %d after dedup",
                len(stored),
                len(live_active),
                len(union),
            )
            return union, "store+live"
        # Both empty → fall through to the seed so the deck still renders.

    elif stored:
        logger.info("shortlist: serving %d stored events", len(stored))
        return stored, "store"

    # No search, no store — legacy live-only path. Only worth running when at least one
    # source adapter is configured (any of Ticketmaster / Eventfrog / Eventbrite /
    # PredictHQ / Songkick / Bandsintown / research). Previously this was gated solely
    # on ticketmaster_key, which silently skipped the live pass on Eventfrog-only setups.
    if not force_live and active_adapters(settings):
        live_raw = await _live_aggregate(settings)
        active_live = _filter_by_city(
            [event for event in live_raw if event.is_active],
            city_display_name,
        )
        if active_live:
            logger.info("shortlist: serving %d live events", len(active_live))
            return active_live, "live"
        logger.info("shortlist: live path yielded no active events; falling back to seed")
    elif not force_live:
        logger.info("shortlist: no live source configured; serving seed")

    seeded = [event for event in seed_events() if event.is_active]
    seeded = _filter_by_city(seeded, city_display_name)
    return seeded, "seed"


@router.get("/shortlist", response_model=ShortlistResponse)
async def get_shortlist(
    q: str | None = None,
    city: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    radius_km: int | None = None,
) -> ShortlistResponse:
    base_settings = get_settings()
    settings, city_display_name = _scope_settings(
        base_settings, city=city, lat=lat, lon=lon, radius_km=radius_km
    )

    # A user search (?q=...) is the moment to invest in a live pass: union the store
    # with a fresh aggregate() so Eventfrog / Tavily / research extractors actually
    # run on demand instead of only being ingested ahead of time.
    force_live = bool(q and q.strip())
    active, source = await _active_events(
        settings,
        city_display_name=city_display_name,
        force_live=force_live,
    )

    if q is not None:
        # Parse the free text into a typed query (never raises) and rank the active events
        # to that intent. Ranking only reorders — it never adds or removes events.
        query = parse_query(q, settings)
        active = rank_events(
            active,
            query,
            reference_point=(settings.default_latitude, settings.default_longitude),
        )
        # Optional LLM re-rank for nuanced semantic relevance (CLAUDE.md: keep per-query
        # LLM cost low — gated on the toggle + key, defensive on any failure).
        if settings.semantic_rerank_enabled and settings.aihub_api_key:
            active = semantic_rerank(active, q, top_n=30)

    return ShortlistResponse(events=active, count=len(active), source=source)
