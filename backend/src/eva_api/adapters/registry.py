"""Adapter registry + the aggregation fan-out.

Picks which source adapters are active given current settings, then fans out across them
concurrently and flattens the results into a single list of canonical events.

TODO(dedup): the same event can arrive from multiple sources; a later step must collapse
these into one canonical record (blocking + fuzzy match on title/venue/date, canonical
venue key = Google Places ``place_id``). For now we return the raw union.
"""

from __future__ import annotations

import asyncio
import logging

from eva_api.adapters.bandsintown import BandsintownAdapter
from eva_api.adapters.base import SourceAdapter
from eva_api.adapters.eventfrog import EventfrogAdapter
from eva_api.adapters.predicthq import PredictHQAdapter
from eva_api.adapters.research_adapter import ResearchAdapter
from eva_api.adapters.songkick import SongkickAdapter
from eva_api.adapters.ticketmaster import TicketmasterAdapter
from eva_api.models import Event
from eva_api.settings import Settings

logger = logging.getLogger(__name__)


def active_adapters(settings: Settings) -> list[SourceAdapter]:
    """Return the adapters that are configured/usable given current settings."""
    adapters: list[SourceAdapter] = []
    if settings.ticketmaster_key:
        adapters.append(TicketmasterAdapter(settings.ticketmaster_key))
    if settings.predicthq_token:
        adapters.append(PredictHQAdapter(settings.predicthq_token))
    if settings.eventfrog_api_key:
        adapters.append(EventfrogAdapter(settings.eventfrog_api_key))
    if settings.songkick_api_key:
        adapters.append(SongkickAdapter(settings.songkick_api_key))
    # Bandsintown is artist-scoped (no city-wide geo endpoint): its geo fetch() is a no-op,
    # so it is registered for completeness/readiness but contributes nothing to a geo pass
    # until an artist-watchlist source drives its fetch_artist() entrypoint.
    if settings.bandsintown_app_id:
        adapters.append(BandsintownAdapter(settings.bandsintown_app_id))
    # Web-research adapter: LLM extraction over curated public Lugano pages (no paid API).
    # Needs the AI Hub LLM, so guard registration on the key being present.
    if settings.research_scraping_enabled and settings.aihub_api_key:
        adapters.append(ResearchAdapter(settings=settings))
    return adapters


async def aggregate(settings: Settings, *, window_days: int = 60) -> list[Event]:
    """Fan out across all active adapters and return the combined (un-deduplicated) events.

    A single adapter failure is logged and skipped rather than failing the whole pass.
    """
    adapters = active_adapters(settings)
    if not adapters:
        return []

    async def _safe_fetch(adapter: SourceAdapter) -> list[Event]:
        try:
            return await adapter.fetch(
                latitude=settings.default_latitude,
                longitude=settings.default_longitude,
                radius_km=settings.default_radius_km,
                window_days=window_days,
            )
        except Exception as exc:  # noqa: BLE001 — isolate per-adapter failures.
            # One dead/misconfigured source must not break aggregation or spam stack
            # traces on every request; a concise warning is enough (the others still serve).
            logger.warning("adapter %s failed during aggregation: %s", adapter.name, exc)
            return []

    results = await asyncio.gather(*(_safe_fetch(a) for a in adapters))
    combined = [event for batch in results for event in batch]
    logger.info("aggregate: %d events from %d adapter(s)", len(combined), len(adapters))
    return combined
