"""Shortlist endpoint: the aggregated, active-filtered set of real events.

Live path: aggregate across configured source adapters. On any failure (or when no source
is configured) fall back to the cold-start seed. Either way, only future/ongoing events
(the active index) are served.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter

from eva_api.adapters.registry import aggregate
from eva_api.data.seed import seed_events
from eva_api.schemas.shortlist import ShortlistResponse
from eva_api.settings import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["shortlist"])


@router.get("/shortlist", response_model=ShortlistResponse)
async def get_shortlist() -> ShortlistResponse:
    settings = get_settings()

    # Live path: try configured adapters first.
    if settings.ticketmaster_api_key:
        try:
            live = await aggregate(settings)
        except Exception:  # noqa: BLE001 — never fail the endpoint on aggregation errors.
            logger.exception("shortlist: live aggregation failed")
            live = []
        active_live = [event for event in live if event.is_active]
        if active_live:
            logger.info("shortlist: serving %d live events", len(active_live))
            return ShortlistResponse(events=active_live, count=len(active_live), source="live")
        # Cold start: the source is down or has no Lugano coverage yet — seed the city
        # rather than serve an empty deck (CLAUDE.md: graceful degradation + cold-start seed).
        logger.info("shortlist: live path yielded no active events; falling back to seed")
    else:
        logger.info("shortlist: no live source configured; serving seed")

    seeded = [event for event in seed_events() if event.is_active]
    return ShortlistResponse(events=seeded, count=len(seeded), source="seed")
