"""On-demand ingest pass: populate the store the app serves from.

The app does NOT call source adapters per request — it serves events recently INGESTED
into the store (CLAUDE.md pipeline: aggregate -> dedupe -> store -> serve). This script is
that ingest step: it gathers a SMALL, capped set of events (a few per source) PLUS the
cold-start seed as dummy data, dedupes the union into canonical records, and upserts them
into the configured store's ``events`` table. The backend is chosen by ``STORE_BACKEND``
(SQLite by default — zero setup —, or Postgres / Supabase).

    uv run python scripts/ingest.py                   # all 3 cities, ~5 per live source + seed
    uv run python scripts/ingest.py --city basel      # ingest one city only
    uv run python scripts/ingest.py --per-source 3    # cap live sources tighter
    uv run python scripts/ingest.py --dummy-only      # seed only (no live source calls)

It is intentionally SMALL: a few results per source so the store stays lean and cheap (the
*prefilter, then aggregate* principle). It is idempotent — re-running upserts on the event
``id`` rather than duplicating. The store's schema is created on demand (SQLite/Postgres),
so a fresh DB just works.

Multi-city (CLAUDE.md "prefilter by geography"): with ``--city`` we ingest that single
city's geo. Without it, we sequentially aggregate for every preset city in
``eva_api.data.cities.CITIES`` so a single run populates Lugano + Basel + Milano. Each city
overrides the geo prefilter for the duration of its ``aggregate()`` call.

CRON: this is the entrypoint a scheduled job will call later to keep the store fresh (NOT
wired to a scheduler yet). Safe to run with no store configured (STORE_BACKEND=none, or a
Postgres/Supabase backend missing its credentials) — it prints setup guidance and exits 0
without touching anything.
"""

from __future__ import annotations

import argparse
import asyncio

from eva_api.adapters.registry import aggregate
from eva_api.data.cities import CITIES, City, get_city
from eva_api.data.seed import seed_events
from eva_api.dedup import dedupe
from eva_api.models import Event
from eva_api.settings import Settings
from eva_api.store import StoreError, get_event_store

_DEFAULT_PER_SOURCE = 5  # keep the store lean: only a few results per source


def _cap_per_source(events: list[Event], per_source: int) -> list[Event]:
    """Cap how many events each source contributes (keeps the ingested set SMALL).

    Sources aren't labelled on the aggregated union, so we approximate "per source" by the
    first source name on each event — good enough to bound the volume for the PoC.
    """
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
    """Return a copy of ``settings`` with the geo prefilter scoped to ``city``."""
    return settings.model_copy(
        update={
            "default_latitude": city.latitude,
            "default_longitude": city.longitude,
            "default_radius_km": city.radius_km,
            "default_city": city.id,
        }
    )


async def _aggregate_for_city(settings: Settings, city: City, *, per_source: int) -> list[Event]:
    """Aggregate live events for a single city, capped per source. Never raises."""
    city_settings = _settings_for_city(settings, city)
    try:
        live = await aggregate(city_settings)
    except Exception as exc:  # noqa: BLE001 — never abort ingest on a source failure.
        print(f"  [{city.id}] WARNING: live aggregation failed ({exc}).")
        return []
    capped = _cap_per_source([e for e in live if e.is_active], per_source)
    print(f"  [{city.id}] Live: {len(capped)} event(s) (capped at {per_source}/source).")
    return capped


async def _gather_events(
    settings: Settings,
    *,
    per_source: int,
    dummy_only: bool,
    cities: list[City],
) -> list[Event]:
    """Gather the SMALL set to ingest: capped live events per city + seed dummy.

    The seed already spans all launch cities (see ``data/seed.py``), so it's added once.
    """
    events: list[Event] = []
    if not dummy_only:
        for city in cities:
            events.extend(await _aggregate_for_city(settings, city, per_source=per_source))
        if not events:
            print("  Live: 0 event(s) (no source configured or no active coverage).")

    seed = seed_events()
    print(f"  Seed (dummy): {len(seed)} event(s).")
    events.extend(seed)
    return events


def _resolve_cities(city_arg: str | None) -> list[City]:
    """Resolve --city into the list to ingest. Missing -> all preset cities."""
    if city_arg is None:
        return list(CITIES.values())
    city = get_city(city_arg)
    if city is None:
        known = ", ".join(sorted(CITIES.keys()))
        raise SystemExit(f"Unknown --city '{city_arg}'. Known cities: {known}.")
    return [city]


async def _run(*, per_source: int, dummy_only: bool, city_arg: str | None) -> int:
    settings = Settings()
    cities = _resolve_cities(city_arg)

    label = ", ".join(c.id for c in cities)
    print(
        f"EVA ingest pass (populate the served store — STORE_BACKEND={settings.store_backend}, "
        f"cities={label})"
    )
    store = get_event_store(settings)
    if store is None:
        print(
            "\n  No store is configured — nothing was written.\n"
            "  Pick a backend with STORE_BACKEND in .env:\n"
            "    STORE_BACKEND=sqlite   (default) — zero setup, writes a local eva.db file.\n"
            "    STORE_BACKEND=postgres           — set DATABASE_URL to your Postgres URL.\n"
            "    STORE_BACKEND=supabase           — set SUPABASE_URL + SUPABASE_KEY, then run\n"
            "                                       backend/supabase/schema.sql in the editor.\n"
            "  Then re-run: uv run python scripts/ingest.py\n"
            "  Until a store is reachable /shortlist serves the live/seed fallback."
        )
        return 0

    print("-" * 72)
    events = await _gather_events(
        settings, per_source=per_source, dummy_only=dummy_only, cities=cities
    )

    # Dedupe the union (live + seed) BEFORE writing so the store keeps canonical records.
    before = len(events)
    events = dedupe(events)
    if before != len(events):
        print(f"  Dedup: {before} -> {len(events)} canonical event(s).")

    try:
        # Create the table on demand so a fresh SQLite/Postgres DB just works. The Supabase
        # store has no ensure_schema (its table is provisioned via schema.sql) — skip it.
        ensure_schema = getattr(store, "ensure_schema", None)
        if callable(ensure_schema):
            ensure_schema()
        written = store.upsert_events(events)
    except StoreError as exc:
        print(f"  ERROR: upsert failed: {exc}")
        print("  Check the store is reachable (DATABASE_URL / SUPABASE_* / SQLite path) and valid.")
        return 1

    print("-" * 72)
    print(f"Ingested {written} event(s) into the store.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="On-demand ingest into the configured store.")
    parser.add_argument(
        "--per-source",
        type=int,
        default=_DEFAULT_PER_SOURCE,
        help=f"Max events kept per live source (default {_DEFAULT_PER_SOURCE}, kept small).",
    )
    parser.add_argument(
        "--dummy-only",
        action="store_true",
        help="Ingest only the cold-start seed (no live source calls).",
    )
    parser.add_argument(
        "--city",
        type=str,
        default=None,
        help=(
            "Optional city id to ingest. Defaults to ALL preset cities "
            f"({', '.join(sorted(CITIES.keys()))})."
        ),
    )
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(
            _run(per_source=args.per_source, dummy_only=args.dummy_only, city_arg=args.city)
        )
    )
