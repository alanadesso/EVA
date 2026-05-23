"""``/places`` endpoint — AI venue cards for a city.

The endpoint resolves the requested city, picks a small set of venues from the seed
registry (the foundational asset; see ``data/seed.py``), and runs the AI place-card
generator over each. Cards are cached in-process for an hour because each one costs an
LLM call and one or more network round-trips (Wikimedia / Reddit / Google Maps / Tavily).

All four CLAUDE.md guardrails hold here:

- **Public data only / attribution mandatory.** Every card carries ``ProfileSource``s.
- **Never invent.** A venue with zero public signals yields no card (skipped, not faked).
- **Profile, not event.** :class:`PlaceCard` has no date field by construction.
- **AI flagged.** ``ai_generated=True`` is a closed literal on every card.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException

from eva_api.data.cities import get_city
from eva_api.data.seed import SEED_VENUES
from eva_api.models.event import EventCategory
from eva_api.models.place_card import PlaceCard
from eva_api.models.venue import Venue
from eva_api.places.generator import generate_place_card
from eva_api.settings import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["places"])

# Cap the number of venues we generate cards for per request — each card is an LLM call.
_MAX_VENUES_PER_CITY = 6
_CACHE_TTL_SECONDS = 3600.0


# Tiny in-process TTL cache keyed by venue id. We cache the *result* of
# ``generate_place_card`` (including ``None`` for "no signals") so a cold-start city with
# unconfigured integrations doesn't hammer the gatherers on every request.
_cache: dict[UUID, tuple[float, PlaceCard | None]] = {}


def _cached_card(venue_id: UUID) -> tuple[bool, PlaceCard | None]:
    """Return ``(hit, value)``. ``hit=False`` means the caller must regenerate."""

    entry = _cache.get(venue_id)
    if entry is None:
        return False, None
    expires_at, value = entry
    if expires_at < time.monotonic():
        _cache.pop(venue_id, None)
        return False, None
    return True, value


def _store_card(venue_id: UUID, card: PlaceCard | None) -> None:
    _cache[venue_id] = (time.monotonic() + _CACHE_TTL_SECONDS, card)


def _category_for(venue: Venue) -> EventCategory:
    """Pick a presentational category for a venue from its loose ``type`` string.

    Drives the card's accent colour + icon. Defaults to ``community`` — a neutral choice
    that doesn't over-claim what the venue is for. Deliberately conservative: better to
    under-label than to fabricate a vibe via the category.
    """

    raw = (venue.type or "").lower()
    if any(needle in raw for needle in ("club", "bar", "lounge", "pub")):
        return EventCategory.NIGHTLIFE
    if any(needle in raw for needle in ("concert", "hall", "theatre", "theater", "opera")):
        return EventCategory.MUSIC
    if any(needle in raw for needle in ("church", "cathedral", "basilica")):
        return EventCategory.MUSIC
    if any(needle in raw for needle in ("gallery", "museum", "exhibition")):
        return EventCategory.ART
    if any(needle in raw for needle in ("restaurant", "trattoria", "osteria", "grotto", "wine")):
        return EventCategory.FOOD_WINE
    if any(needle in raw for needle in ("stadium", "arena", "field")):
        return EventCategory.SPORTS
    return EventCategory.COMMUNITY


async def _card_for(venue: Venue) -> PlaceCard | None:
    """Get a card for ``venue`` (cache-aware)."""

    hit, cached = _cached_card(venue.id)
    if hit:
        return cached
    settings = get_settings()
    card = await generate_place_card(
        venue,
        category=_category_for(venue),
        settings=settings,
    )
    _store_card(venue.id, card)
    return card


@router.get("/places")
async def get_places(city: str | None = None) -> dict[str, Any]:
    """Return AI venue cards for ``city`` (defaults to ``settings.default_city``)."""

    settings = get_settings()
    city_id = (city or settings.default_city).strip().lower()
    resolved = get_city(city_id)
    if resolved is None:
        raise HTTPException(status_code=404, detail=f"unknown city: {city_id!r}")

    venues = SEED_VENUES.get(resolved.id, [])[:_MAX_VENUES_PER_CITY]
    if not venues:
        return {"city": resolved.id, "count": 0, "place_cards": []}

    # Generate cards concurrently — each ``_card_for`` mostly waits on I/O (LLM + image
    # fetch + signal gatherers), so awaiting them in parallel cuts the wall time.
    results = await asyncio.gather(*(_card_for(v) for v in venues), return_exceptions=True)

    cards: list[PlaceCard] = []
    for venue, result in zip(venues, results, strict=True):
        if isinstance(result, BaseException):
            logger.warning("Place card generation crashed for %s: %s", venue.name, result)
            continue
        if result is None:
            # No public signals — skip rather than invent.
            continue
        cards.append(result)

    return {
        "city": resolved.id,
        "count": len(cards),
        "place_cards": [card.model_dump(mode="json") for card in cards],
    }
