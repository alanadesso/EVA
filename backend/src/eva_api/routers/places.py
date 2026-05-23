"""``/places`` endpoint — AI venue cards for a city.

Two-layer serving strategy (CLAUDE.md: graceful degradation + the user's "no loading
times" requirement):

1. **Store-first.** Read pre-warmed :class:`PlaceCard`s from
   :class:`~eva_api.store.SqlPlaceCardStore` (populated by ``scripts/prewarm.py``). This
   is the hot path: no LLM call, no Wikimedia/Unsplash round trip, no Overpass query —
   the response is essentially a JSON column read.

2. **Cold-city fallback.** When the store is empty for a city (e.g. nobody has run
   prewarm yet, or it's a brand-new city), generate cards on demand from
   ``SEED_VENUES`` augmented with :func:`~eva_api.research.osm.discover_city_venues`,
   so users still see *something* instead of an empty page. Keeps the previous
   behaviour as a strict superset.

All four CLAUDE.md guardrails hold on both paths:

- **Public data only / attribution mandatory.** Every card carries ``ProfileSource``s.
- **Never invent.** A venue with zero public signals yields no card (skipped, not faked).
- **Profile, not event.** :class:`PlaceCard` has no date field by construction.
- **AI flagged.** ``ai_generated=True`` is a closed literal on every card.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from eva_api.data.cities import City, get_city
from eva_api.data.seed import SEED_VENUES
from eva_api.models.event import EventCategory
from eva_api.models.place_card import PlaceCard
from eva_api.models.venue import Venue
from eva_api.places.generator import generate_place_card
from eva_api.research.osm import discover_city_venues
from eva_api.settings import Settings, get_settings
from eva_api.store import StoreError, get_place_card_store

logger = logging.getLogger(__name__)

router = APIRouter(tags=["places"])

# Hard cap on how many cards a single /places call ever returns (or generates on the
# cold-city path). The user reported "too few bars/places" — bumped from 6 to 15 so
# Lugano's 5 seed venues + OSM discovery can actually show real volume.
_MAX_VENUES_PER_CITY = 15


def _category_for(venue: Venue) -> EventCategory:
    """Pick a presentational category for a venue from its loose ``type`` string.

    Drives the card's accent colour + icon. Defaults to ``community`` — a neutral choice
    that doesn't over-claim what the venue is for. Deliberately conservative: better to
    under-label than to fabricate a vibe via the category.
    """

    raw = (venue.type or "").lower()
    if any(needle in raw for needle in ("club", "bar", "lounge", "pub", "biergarten")):
        return EventCategory.NIGHTLIFE
    if any(
        needle in raw
        for needle in ("concert", "hall", "theatre", "theater", "opera", "music_venue", "cinema")
    ):
        return EventCategory.MUSIC
    if any(needle in raw for needle in ("church", "cathedral", "basilica")):
        return EventCategory.MUSIC
    if any(needle in raw for needle in ("gallery", "museum", "exhibition", "arts_centre")):
        return EventCategory.ART
    if any(
        needle in raw
        for needle in ("restaurant", "trattoria", "osteria", "grotto", "wine", "cafe", "coffee")
    ):
        return EventCategory.FOOD_WINE
    if any(needle in raw for needle in ("stadium", "arena", "field")):
        return EventCategory.SPORTS
    return EventCategory.COMMUNITY


def _seed_dedup_key(venue: Venue) -> tuple[str, float, float]:
    """Stable identity for cross-source venue dedupe: (name, lat≈, lon≈).

    Coordinates are rounded to ~100m so an OSM-discovered venue and its seed twin
    collapse together even if their coords drift slightly.
    """
    lat = round(venue.latitude or 0.0, 3)
    lon = round(venue.longitude or 0.0, 3)
    return ((venue.name or "").strip().lower(), lat, lon)


async def _select_venues(city: City, settings: Settings) -> list[Venue]:
    """Pick the venues we'll generate cards for on the cold-city fallback path.

    Seed venues come first (curated, predictable). When that doesn't fill the slate,
    augment from OSM discovery — deduped against the seed by (name, ≈coords) so we
    don't double up venues that are in both lists. Capped at ``_MAX_VENUES_PER_CITY``.

    The Overpass call inside ``discover_city_venues`` uses a synchronous httpx client
    with a 30s timeout, so it is offloaded to a worker thread via ``asyncio.to_thread``
    — otherwise it would block the event loop and stall every concurrent request.
    """
    seed = list(SEED_VENUES.get(city.id, []))
    if len(seed) >= _MAX_VENUES_PER_CITY:
        return seed[:_MAX_VENUES_PER_CITY]

    remaining = _MAX_VENUES_PER_CITY - len(seed)
    try:
        discovered = await asyncio.to_thread(
            discover_city_venues, city, settings, limit=remaining * 2
        )
    except Exception as exc:  # noqa: BLE001 — discovery must never break /places.
        logger.warning("OSM discovery failed for %s: %s", city.id, exc)
        discovered = []

    seen = {_seed_dedup_key(v) for v in seed}
    for venue in discovered:
        key = _seed_dedup_key(venue)
        if key in seen:
            continue
        seen.add(key)
        seed.append(venue)
        if len(seed) >= _MAX_VENUES_PER_CITY:
            break
    return seed


async def _generate_cards(venues: list[Venue], settings: Settings) -> list[PlaceCard]:
    """Run :func:`generate_place_card` over ``venues`` concurrently. Skips ``None`` and
    isolates per-venue failures so one bad venue can't sink the response."""

    async def _one(venue: Venue) -> PlaceCard | None:
        return await generate_place_card(
            venue,
            category=_category_for(venue),
            settings=settings,
        )

    results = await asyncio.gather(*(_one(v) for v in venues), return_exceptions=True)
    cards: list[PlaceCard] = []
    for venue, result in zip(venues, results, strict=True):
        if isinstance(result, BaseException):
            logger.warning("Place card generation crashed for %s: %s", venue.name, result)
            continue
        if result is None:
            continue
        cards.append(result)
    return cards


def _read_stored(city_id: str, settings: Settings) -> list[PlaceCard]:
    """Best-effort store read. Returns ``[]`` when the store is absent or errors."""
    try:
        store = get_place_card_store(settings)
    except StoreError:
        logger.exception("places: store init failed; falling back to on-demand")
        return []
    if store is None:
        return []
    try:
        return store.list_for_city(city_id)
    except StoreError:
        logger.exception("places: store read failed; falling back to on-demand")
        return []


@router.get("/places")
async def get_places(city: str | None = None) -> dict[str, Any]:
    """Return AI venue cards for ``city`` (defaults to ``settings.default_city``).

    Reads pre-warmed cards from the store first (instant response). On a store miss,
    falls back to generating cards on demand so a brand-new / un-prewarmed city still
    renders — never empty just because nobody ran prewarm.
    """

    settings = get_settings()
    city_id = (city or settings.default_city).strip().lower()
    resolved = get_city(city_id)
    if resolved is None:
        raise HTTPException(status_code=404, detail=f"unknown city: {city_id!r}")

    stored = _read_stored(resolved.id, settings)
    if stored:
        logger.info("places: serving %d stored cards for %s", len(stored), resolved.id)
        return {
            "city": resolved.id,
            "count": len(stored),
            "place_cards": [card.model_dump(mode="json") for card in stored],
            "source": "store",
        }

    venues = await _select_venues(resolved, settings)
    if not venues:
        return {"city": resolved.id, "count": 0, "place_cards": [], "source": "live"}

    cards = await _generate_cards(venues, settings)
    logger.info("places: served %d on-demand cards for %s (cold)", len(cards), resolved.id)
    return {
        "city": resolved.id,
        "count": len(cards),
        "place_cards": [card.model_dump(mode="json") for card in cards],
        "source": "live",
    }
