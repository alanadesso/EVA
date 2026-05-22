"""Shortlist endpoint: the aggregated, active-filtered set of real events.

Live path: aggregate across configured source adapters. On any failure (or when no source
is configured) fall back to the cold-start seed. Either way, only future/ongoing events
(the active index) are served.

When the optional ``q`` query param is provided, the free text is parsed into a typed
``EventQuery`` (AI Hub, with a deterministic heuristic fallback) and the active events are
**narrowed and ranked** to that intent before being returned. The AI only reorders real,
source-linked events — it never invents or strips attribution (CLAUDE.md).
"""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter

from eva_api.adapters.registry import aggregate
from eva_api.data.seed import seed_events
from eva_api.models import Event
from eva_api.query import parse_query
from eva_api.ranking import rank_events
from eva_api.schemas.shortlist import ShortlistResponse
from eva_api.settings import Settings, get_settings
from eva_api.store import StoreError, get_event_store

logger = logging.getLogger(__name__)

router = APIRouter(tags=["shortlist"])


async def _active_events(
    settings: Settings,
) -> tuple[list[Event], Literal["store", "live", "seed"]]:
    """Return the active-index events plus their source label ("store"/"live"/"seed").

    Store path FIRST (the normal path: events recently ingested into Supabase, served
    without hitting source adapters per request). When the store is unconfigured, empty,
    or errors, degrade gracefully to the existing live aggregation, then to the cold-start
    seed. The active-index filter and the source-link invariant hold on every path.
    """

    if settings.supabase_enabled:
        try:
            store = get_event_store(settings)
            if store is not None:
                stored = [event for event in store.list_active_events() if event.is_active]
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
        if active_live:
            logger.info("shortlist: serving %d live events", len(active_live))
            return active_live, "live"
        # Cold start: the source is down or has no Lugano coverage yet — seed the city
        # rather than serve an empty deck (CLAUDE.md: graceful degradation + cold-start seed).
        logger.info("shortlist: live path yielded no active events; falling back to seed")
    else:
        logger.info("shortlist: no live source configured; serving seed")

    seeded = [event for event in seed_events() if event.is_active]
    return seeded, "seed"


@router.get("/shortlist", response_model=ShortlistResponse)
async def get_shortlist(q: str | None = None) -> ShortlistResponse:
    settings = get_settings()

    active, source = await _active_events(settings)

    if q is not None:
        # Parse the free text into a typed query (never raises) and rank the active events
        # to that intent. Ranking only reorders — it never adds or removes events.
        query = parse_query(q, settings)
        active = rank_events(
            active,
            query,
            reference_point=(settings.default_latitude, settings.default_longitude),
        )

    return ShortlistResponse(events=active, count=len(active), source=source)
