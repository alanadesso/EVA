"""On-demand ingest pass: populate the Supabase store the app serves from.

The app does NOT call source adapters per request — it serves events recently INGESTED
into the store (CLAUDE.md pipeline: aggregate -> store -> serve). This script is that
ingest step: it gathers a SMALL, capped set of events (a few per source) PLUS the
cold-start seed as dummy data, and upserts them into the Supabase ``events`` table.

    uv run python scripts/ingest.py                   # ~5 per live source + seed dummy data
    uv run python scripts/ingest.py --per-source 3    # cap live sources tighter
    uv run python scripts/ingest.py --dummy-only      # seed only (no live source calls)

It is intentionally SMALL: a few results per source so the store stays lean and cheap (the
*prefilter, then aggregate* principle). It is idempotent — re-running upserts on the event
``id`` rather than duplicating.

CRON: this is the entrypoint a scheduled job will call later to keep the store fresh (NOT
wired to a scheduler yet). Safe to run with no Supabase keys configured — it prints setup
guidance and exits 0 without touching anything.
"""

from __future__ import annotations

import argparse
import asyncio

from eva_api.adapters.registry import aggregate
from eva_api.data.seed import seed_events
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


async def _gather_events(settings: Settings, *, per_source: int, dummy_only: bool) -> list[Event]:
    """Gather the SMALL set to ingest: capped live events (unless dummy-only) + seed dummy."""
    events: list[Event] = []
    if not dummy_only:
        try:
            live = await aggregate(settings)
        except Exception as exc:  # noqa: BLE001 — never abort ingest on a source failure.
            print(f"  WARNING: live aggregation failed ({exc}); using seed dummy data only.")
            live = []
        capped = _cap_per_source([e for e in live if e.is_active], per_source)
        if capped:
            print(f"  Live: {len(capped)} event(s) (capped at {per_source}/source).")
        else:
            print("  Live: 0 event(s) (no source configured or no active coverage).")
        events.extend(capped)

    seed = seed_events()
    print(f"  Seed (dummy): {len(seed)} event(s).")
    events.extend(seed)
    return events


async def _run(*, per_source: int, dummy_only: bool) -> int:
    settings = Settings()

    print("EVA ingest pass (populate the served Supabase store)")
    if not settings.supabase_enabled:
        print(
            "\n  Supabase is not configured — nothing was written.\n"
            "  To enable the store:\n"
            "    1. Set SUPABASE_URL and SUPABASE_KEY in .env\n"
            "       (service-role key for the ingest writer; anon key also works).\n"
            "    2. Run backend/supabase/schema.sql in the Supabase SQL editor to create\n"
            "       the `events` table.\n"
            "    3. Re-run: uv run python scripts/ingest.py\n"
            "  Until then /shortlist serves the live/seed fallback (graceful degradation)."
        )
        return 0

    print("-" * 72)
    events = await _gather_events(settings, per_source=per_source, dummy_only=dummy_only)

    store = get_event_store(settings)
    if store is None:  # defensive: supabase_enabled was True, so this shouldn't happen.
        print("  Store unavailable despite configured keys — nothing written.")
        return 0

    try:
        written = store.upsert_events(events)
    except StoreError as exc:
        print(f"  ERROR: upsert failed: {exc}")
        print("  Check the table exists (run backend/supabase/schema.sql) and the key is valid.")
        return 1

    print("-" * 72)
    print(f"Ingested {written} event(s) into the store.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="On-demand ingest into the Supabase store.")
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
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(_run(per_source=args.per_source, dummy_only=args.dummy_only))
    )
