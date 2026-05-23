"""Pre-warm pass: populate the stores the app reads from at request time.

The user requirement: opening the app must show events, place cards, and images
INSTANTLY — no loading spinners on cold start. Concretely that means every expensive
piece of work (source-adapter fan-out, LLM card summary, Wikimedia/Unsplash image
lookup, OSM venue discovery) happens HERE, ahead of time, into the persistence
stores. ``/shortlist`` and ``/places`` are then just JSON-column reads.

What this script does, per preset city (Lugano, Basel, Milano):

1. **Events.** Run :func:`eva_api.adapters.registry.aggregate` (already used by
   ``scripts/ingest.py``), cap per source, union with the cold-start seed, dedupe,
   upsert into the configured event store.
2. **Venue slate.** ``SEED_VENUES[city]`` ∪
   :func:`eva_api.research.osm.discover_city_venues` (deduped by name + rounded coords).
3. **Place cards.** Run :func:`eva_api.places.generator.generate_place_card`
   concurrently over the slate — this fetches the Wikimedia/Unsplash image URL inside
   its own pipeline. Venues with no public signal yield no card (CLAUDE.md: never
   fabricate). Atomically replace the per-city slate via ``replace_city_cards``.

Usage::

    uv run python scripts/prewarm.py                  # all preset cities
    uv run python scripts/prewarm.py --city lugano    # one city only
    uv run python scripts/prewarm.py --per-source 25  # cap each event source tighter
    uv run python scripts/prewarm.py --events-only    # skip the place-card pass
    uv run python scripts/prewarm.py --dummy-only     # seed events only, no live calls

Idempotent. Safe to re-run. Each city is isolated — a failure in one does NOT abort
the others (matches ingest semantics). A future cron entry will call this; today it
is invoked manually before launching the app.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from collections.abc import Iterable

from eva_api.adapters.registry import aggregate
from eva_api.data.cities import CITIES, City, get_city
from eva_api.data.seed import seed_events
from eva_api.dedup import dedupe
from eva_api.models import Event
from eva_api.models.place_card import PlaceCard
from eva_api.models.venue import Venue
from eva_api.places.generator import generate_place_card
from eva_api.routers.places import _category_for, _select_venues
from eva_api.settings import Settings
from eva_api.store import StoreError, get_event_store, get_place_card_store

logger = logging.getLogger(__name__)

# Mirror the ingest default; user can override on the CLI.
_DEFAULT_PER_SOURCE = 50


def _cap_per_source(events: list[Event], per_source: int) -> list[Event]:
    """Cap how many events each source contributes (matches scripts/ingest.py)."""
    counts: dict[str, int] = {}
    capped: list[Event] = []
    for event in events:
        key = event.sources[0].name if event.sources else "?"
        if counts.get(key, 0) >= per_source:
            continue
        counts[key] = counts.get(key, 0) + 1
        capped.append(event)
    return capped


def _settings_for_city(settings: Settings, city: City) -> Settings:
    return settings.model_copy(
        update={
            "default_latitude": city.latitude,
            "default_longitude": city.longitude,
            "default_radius_km": city.radius_km,
            "default_city": city.id,
        }
    )


async def _generate_cards_for(venues: Iterable[Venue], settings: Settings) -> list[PlaceCard]:
    async def _one(venue: Venue) -> PlaceCard | None:
        try:
            return await generate_place_card(
                venue,
                category=_category_for(venue),
                settings=settings,
            )
        except Exception as exc:  # noqa: BLE001 — never abort the city on one bad venue.
            logger.warning("Card generation crashed for %s: %s", venue.name, exc)
            return None

    results = await asyncio.gather(*(_one(v) for v in venues))
    return [card for card in results if card is not None]


async def _events_pass(
    settings: Settings,
    city: City,
    *,
    per_source: int,
    dummy_only: bool,
) -> list[Event]:
    """Aggregate + cap + add seed, in the city's geo scope. Never raises."""
    city_settings = _settings_for_city(settings, city)
    events: list[Event] = []
    if not dummy_only:
        try:
            live = await aggregate(city_settings)
        except Exception as exc:  # noqa: BLE001 — never abort on one bad source.
            print(f"  [{city.id}] WARNING: live aggregation failed ({exc}).")
            live = []
        events.extend(_cap_per_source([e for e in live if e.is_active], per_source))
        print(f"  [{city.id}] Events: {len(events)} live (capped at {per_source}/source).")

    # The seed already spans all preset cities; the EventStore is global so we don't need
    # to add it per-city — but doing so makes the per-city counts honest and is idempotent.
    seed = [event for event in seed_events() if event.is_active]
    events.extend(seed)
    return events


async def _places_pass(settings: Settings, city: City) -> list[PlaceCard]:
    """Build the per-city place-card slate (no persistence here; the caller handles it)."""
    city_settings = _settings_for_city(settings, city)
    # _select_venues offloads the sync Overpass POST onto a worker thread for us.
    venues = await _select_venues(city, city_settings)
    if not venues:
        print(f"  [{city.id}] Places: 0 venue(s) — nothing to summarise.")
        return []
    print(f"  [{city.id}] Places: {len(venues)} venue(s) (seed + OSM discovery).")
    cards = await _generate_cards_for(venues, city_settings)
    print(
        f"  [{city.id}] Places: {len(cards)} card(s) generated "
        f"({len(venues) - len(cards)} skipped — no public signal)."
    )
    return cards


def _resolve_cities(city_arg: str | None) -> list[City]:
    if city_arg is None:
        return list(CITIES.values())
    city = get_city(city_arg)
    if city is None:
        known = ", ".join(sorted(CITIES.keys()))
        raise SystemExit(f"Unknown --city '{city_arg}'. Known cities: {known}.")
    return [city]


async def _run(
    *,
    per_source: int,
    dummy_only: bool,
    city_arg: str | None,
    events_only: bool,
) -> int:
    settings = Settings()
    cities = _resolve_cities(city_arg)

    label = ", ".join(c.id for c in cities)
    print(f"EVA prewarm pass (STORE_BACKEND={settings.store_backend}, cities={label})")

    event_store = get_event_store(settings)
    place_card_store = get_place_card_store(settings) if not events_only else None

    if event_store is None and (events_only or place_card_store is None):
        # Nothing to persist into — old ingest behaviour was to print setup guidance
        # and exit cleanly rather than burn live source-API quotas on results we'll
        # immediately discard. Keep that, scaled for the prewarm scope.
        print(
            "\n  No store is configured — nothing will be persisted.\n"
            "  Set STORE_BACKEND in .env (sqlite is the zero-setup default).\n"
            "  Until then, /shortlist and /places fall back to live/seed paths.\n"
        )
        return 0

    if event_store is None:
        print(
            "\n  No event store is configured — events will not be persisted.\n"
            "  Set STORE_BACKEND in .env (sqlite is the zero-setup default).\n"
        )
    if not events_only and place_card_store is None:
        print(
            "\n  No SQL place-card store available for STORE_BACKEND="
            f"{settings.store_backend!r}.\n"
            "  Place cards will not be persisted; the /places endpoint will fall back\n"
            "  to on-demand generation on each request.\n"
        )

    print("-" * 72)

    total_events = 0
    total_cards = 0
    for city in cities:
        events = await _events_pass(settings, city, per_source=per_source, dummy_only=dummy_only)

        # Dedupe per-city (the union of capped live + global seed); the store keys on
        # event id so cross-city writes also stay idempotent.
        deduped = dedupe(events)
        if event_store is not None and deduped:
            try:
                ensure_schema = getattr(event_store, "ensure_schema", None)
                if callable(ensure_schema):
                    ensure_schema()
                event_store.upsert_events(deduped)
                total_events += len(deduped)
            except StoreError as exc:
                print(f"  [{city.id}] ERROR: event upsert failed: {exc}")

        if events_only:
            continue

        cards = await _places_pass(settings, city)
        if place_card_store is not None:
            if not cards:
                # Generated zero cards this run (LLM down, all gatherers degraded, …).
                # Do NOT wipe the previously cached slate — that would turn a transient
                # degradation into a hard empty page until the next successful prewarm.
                # Operators can force a wipe with: --force (not implemented yet).
                print(
                    f"  [{city.id}] Places: skipping store update — generated 0 cards "
                    "(preserving previous slate)."
                )
            else:
                try:
                    place_card_store.replace_city_cards(city.id, cards)
                    total_cards += len(cards)
                except StoreError as exc:
                    print(f"  [{city.id}] ERROR: place card upsert failed: {exc}")

    print("-" * 72)
    print(
        f"Prewarm complete. Events persisted: {total_events}. Place cards persisted: {total_cards}."
    )
    return 0


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pre-warm the event + place-card stores so the app opens instantly."
    )
    parser.add_argument(
        "--per-source",
        type=int,
        default=_DEFAULT_PER_SOURCE,
        help=f"Max events per live source (default {_DEFAULT_PER_SOURCE}).",
    )
    parser.add_argument(
        "--dummy-only",
        action="store_true",
        help="Skip live source calls; persist only the cold-start seed.",
    )
    parser.add_argument(
        "--city",
        type=str,
        default=None,
        help=(
            "Optional city id to prewarm. Defaults to ALL preset cities "
            f"({', '.join(sorted(CITIES.keys()))})."
        ),
    )
    parser.add_argument(
        "--events-only",
        action="store_true",
        help="Skip the place-card pass (LLM + image lookup). Used by scripts/ingest.py.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    return asyncio.run(
        _run(
            per_source=args.per_source,
            dummy_only=args.dummy_only,
            city_arg=args.city,
            events_only=args.events_only,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
