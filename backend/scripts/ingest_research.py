"""On-demand web-research ingestion pass over the curated Lugano source pages.

Run ONE extraction pass over ``LUGANO_SOURCE_URLS`` using the research extractor (Apify-
backed when ``apify_research_enabled`` + ``apify_default_key`` are set, otherwise the raw-
HTTP fallback) and print a per-URL summary: extracted-event count, a few titles + their
source URLs, and how many candidates were routed to moderation.

This is the deliberate ON-DEMAND entrypoint: scraping must never be triggered per
``/shortlist`` request, so heavy/credit-consuming Apify rendering only happens when a human
runs this script.

    uv run python scripts/ingest_research.py            # minimal: 1 page (default)
    uv run python scripts/ingest_research.py --limit 3  # first 3 sources
    uv run python scripts/ingest_research.py --all       # every curated source

COST WARNING: when ``APIFY_RESEARCH_ENABLED=true`` and ``APIFY_DEFAULT_KEY`` is set, each
page is rendered through an Apify actor, which CONSUMES FREE-plan Apify credits (the
website-content-crawler rents a browser). The default is therefore MINIMAL — one page per
run — so a pass costs as little as possible. Safe to run with no keys configured — it will
use the raw-HTTP fallback (and typically extract nothing from JS-heavy pages).
"""

from __future__ import annotations

import argparse
import asyncio

from eva_api.data.lugano_sources import LUGANO_SOURCE_URLS
from eva_api.research import moderation
from eva_api.research.extractor import CandidateEvent, extract_events_from_page
from eva_api.settings import Settings

_MAX_TITLES_SHOWN = 3
_DEFAULT_LIMIT = 1  # minimal by default — one page per run to keep Apify credit use low


def _fetcher_label(settings: Settings) -> str:
    if settings.apify_research_enabled and settings.apify_default_key:
        return "Apify (JS-rendering actor) — CONSUMES FREE-plan credits"
    if settings.apify_research_enabled and not settings.apify_default_key:
        return "raw HTTP (Apify enabled but APIFY_DEFAULT_KEY is unset)"
    return "raw HTTP (Apify disabled — set APIFY_RESEARCH_ENABLED=true + APIFY_DEFAULT_KEY)"


async def _run(limit: int | None = _DEFAULT_LIMIT) -> None:
    settings = Settings()
    moderation.clear()

    urls = LUGANO_SOURCE_URLS if limit is None else LUGANO_SOURCE_URLS[:limit]

    print("EVA web-research ingestion pass")
    print(f"  Page fetcher: {_fetcher_label(settings)}")
    if not settings.aihub_api_key:
        print(
            "  WARNING: AIHUB_API_KEY is unset — LLM extraction will fail and every page "
            "will yield 0 events (nothing extracted)."
        )
    print(f"  Sources: {len(urls)} of {len(LUGANO_SOURCE_URLS)} (minimal default keeps cost low)")
    print("-" * 72)

    total_confident = 0
    total_review = 0

    for url in urls:
        try:
            candidates: list[CandidateEvent] = await extract_events_from_page(url, settings)
        except Exception as exc:  # noqa: BLE001 — one bad page must not abort the pass.
            print(f"[ERROR] {url}\n    extraction failed: {exc}")
            continue

        confident = [c for c in candidates if not c.needs_review]
        review = [c for c in candidates if c.needs_review]
        total_confident += len(confident)
        total_review += len(review)

        print(
            f"[{len(candidates):>3} extracted] {url}"
            f"  ({len(confident)} confident, {len(review)} -> moderation)"
        )
        for candidate in candidates[:_MAX_TITLES_SHOWN]:
            flag = " (needs review)" if candidate.needs_review else ""
            source = candidate.event.sources[0].url if candidate.event.sources else "?"
            print(f"    - {candidate.event.title}{flag}\n        source: {source}")

    print("-" * 72)
    print(
        f"Total: {total_confident} confident event(s), "
        f"{total_review} routed to moderation "
        f"(moderation queue now holds {len(moderation.pending())})."
    )
    if total_confident == 0 and total_review == 0:
        print(
            "Nothing extracted. If pages are JS-heavy, enable Apify "
            "(APIFY_RESEARCH_ENABLED=true + APIFY_DEFAULT_KEY) and ensure AIHUB_API_KEY is "
            "set."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Minimal on-demand web-research ingestion.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--limit",
        type=int,
        default=_DEFAULT_LIMIT,
        help=f"How many curated source pages to scrape (default {_DEFAULT_LIMIT}, minimal).",
    )
    group.add_argument(
        "--all", action="store_true", help="Scrape every curated source (costs the most credit)."
    )
    args = parser.parse_args()
    asyncio.run(_run(limit=None if args.all else args.limit))
