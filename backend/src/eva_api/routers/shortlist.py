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

import logging
from typing import Literal

from fastapi import APIRouter

from eva_api.adapters.registry import aggregate
from eva_api.data.cities import get_city
from eva_api.data.seed import seed_events
from eva_api.models import Event
from eva_api.query import parse_query
from eva_api.ranking import rank_events
from eva_api.ranking.ranker import semantic_rerank
from eva_api.schemas.shortlist import ShortlistResponse
from eva_api.settings import Settings, get_settings
from eva_api.store import StoreError, get_event_store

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

    Case-insensitive equality. If no events match, return the original list rather than
    an empty one — the city filter must not break the endpoint when the store hasn't yet
    been seeded for that city (CLAUDE.md: graceful degradation).
    """
    if not city_display_name:
        return events
    needle = city_display_name.strip().lower()
    filtered = [e for e in events if (e.venue.city or "").strip().lower() == needle]
    return filtered if filtered else events


async def _active_events(
    settings: Settings,
    *,
    city_display_name: str | None = None,
) -> tuple[list[Event], Literal["store", "live", "seed"]]:
    """Return the active-index events plus their source label ("store"/"live"/"seed").

    Store path FIRST (the normal path: events recently ingested into the configured store
    — SQLite by default, Postgres or Supabase optionally — served without hitting source
    adapters per request). When the store is unconfigured, empty, or errors, degrade
    gracefully to the existing live aggregation, then to the cold-start seed. The
    active-index filter and the source-link invariant hold on every path.
    """

    try:
        store = get_event_store(settings)
        if store is not None:
            stored = [event for event in store.list_active_events() if event.is_active]
            stored = _filter_by_city(stored, city_display_name)
            if stored:
                logger.info("shortlist: serving %d stored events", len(stored))
                return stored, "store"
            logger.info("shortlist: store empty; falling back to live/seed")
    except StoreError:
        # The store is configured but unreachable/broken — never fail the endpoint,
        # fall through to the live/seed path (CLAUDE.md: graceful degradation).
        logger.exception("shortlist: store read failed; falling back to live/seed")

    if settings.ticketmaster_key:
        try:
            live = await aggregate(settings)
        except Exception:  # noqa: BLE001 — never fail the endpoint on aggregation errors.
            logger.exception("shortlist: live aggregation failed")
            live = []
        active_live = [event for event in live if event.is_active]
        active_live = _filter_by_city(active_live, city_display_name)
        if active_live:
            logger.info("shortlist: serving %d live events", len(active_live))
            return active_live, "live"
        # Cold start: the source is down or has no Lugano coverage yet — seed the city
        # rather than serve an empty deck (CLAUDE.md: graceful degradation + cold-start seed).
        logger.info("shortlist: live path yielded no active events; falling back to seed")
    else:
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

    active, source = await _active_events(settings, city_display_name=city_display_name)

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
