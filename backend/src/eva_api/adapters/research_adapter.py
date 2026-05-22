"""Web-research source adapter (LLM extraction over public Lugano program pages).

Instead of a paid API, this adapter aggregates real events from a curated list of PUBLIC
Lugano event/program pages by driving the existing research/extraction agent
(``eva_api.research.extractor``). The extractor fetches each page, asks the AI Hub LLM to
**extract, never fabricate**, and validates each result into a source-linked canonical
``Event``.

CLAUDE.md guardrails honored here:
- **robots.txt**: before fetching a URL we consult its host's ``robots.txt`` (cached per
  host) and skip any URL whose path is disallowed for our user-agent.
- **rate-limit**: a small polite delay between page fetches.
- **cache**: an in-process TTL cache keyed on the source-url set, so repeated ``/shortlist``
  requests don't re-run the slow/costly LLM extraction.
- **attribution + delete-on-request**: every emitted event keeps its source URL (set by the
  extractor); the curated source list documents the delete-on-request commitment.
- **extract-never-fabricate / moderation**: low-confidence (``needs_review``) candidates are
  already enqueued to the moderation queue by the extractor and are EXCLUDED from the live
  shortlist here; only confident candidates surface to users.

Note: this adapter does **not** geo-filter by ``latitude``/``longitude``/``radius_km`` — the
curated pages are already Lugano-scoped, so those params are accepted only for
``SourceAdapter`` interface compatibility and intentionally ignored.
"""

from __future__ import annotations

import asyncio
import logging
import time
import urllib.error
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from eva_api.adapters.base import SourceAdapter
from eva_api.data.lugano_sources import LUGANO_SOURCE_URLS
from eva_api.models import Event
from eva_api.research.extractor import extract_events_from_page
from eva_api.settings import Settings

logger = logging.getLogger(__name__)

# Identifies us to robots.txt; mirrors the extractor's fetch user-agent product token.
_USER_AGENT = "EVA-ResearchAgent"

# Polite pause between page fetches (seconds) — we hit several hosts in one pass.
_RATE_LIMIT_SECONDS = 1.0

# LLM extraction is slow and costly: cache an extraction pass for a long window so repeated
# shortlist requests reuse it.
_CACHE_TTL_SECONDS = 3600.0


class ResearchAdapter(SourceAdapter):
    """Aggregates events from curated public Lugano pages via the LLM extraction agent."""

    name = "research"

    def __init__(
        self,
        source_urls: list[str] = LUGANO_SOURCE_URLS,
        *,
        max_pages: int = 4,
        settings: Settings | None = None,
    ) -> None:
        self._source_urls = list(source_urls)
        self._max_pages = max_pages
        # Settings carry the AI Hub key + review threshold the extractor needs. Captured at
        # construction (the registry only builds us when the key is present).
        self._settings = settings or Settings()
        # Per-host robots parser cache: host -> RobotFileParser | None (None = fetch failed).
        self._robots: dict[str, RobotFileParser | None] = {}
        # TTL cache keyed on the set of URLs we extract -> (expires_at, events).
        self._cache: dict[frozenset[str], tuple[float, list[Event]]] = {}

    async def fetch(
        self,
        *,
        latitude: float,
        longitude: float,
        radius_km: int,
        window_days: int,
    ) -> list[Event]:
        """Extract confident events from the curated pages.

        ``latitude``/``longitude``/``radius_km`` are ignored (pages are Lugano-scoped); the
        params exist for ``SourceAdapter`` interface compatibility. Never raises on a single
        page failure — logs and continues.
        """
        urls = self._source_urls[: self._max_pages]
        cache_key = frozenset(urls)
        now = time.monotonic()

        cached = self._cache.get(cache_key)
        if cached is not None and cached[0] > now:
            logger.debug("research: cache hit for %d page(s)", len(urls))
            return cached[1]

        events: list[Event] = []
        for index, url in enumerate(urls):
            if not self._robots_allows(url):
                logger.info("research: skipping %s (disallowed by robots.txt)", url)
                continue

            # Rate-limit politely between actual fetches (not before the first).
            if index > 0:
                await asyncio.sleep(_RATE_LIMIT_SECONDS)

            try:
                candidates = await extract_events_from_page(url, self._settings)
            except Exception as exc:  # noqa: BLE001 — one bad page must not abort the pass.
                logger.warning("research: extraction failed for %s: %s", url, exc)
                continue

            for candidate in candidates:
                # Low-confidence candidates are already enqueued to moderation by the
                # extractor; exclude them from the live shortlist (don't double-enqueue).
                if candidate.needs_review:
                    continue
                events.append(candidate.event)

        self._cache[cache_key] = (now + _CACHE_TTL_SECONDS, events)
        logger.info("research: %d confident event(s) from %d page(s)", len(events), len(urls))
        return events

    def _robots_allows(self, url: str) -> bool:
        """Return whether ``url``'s path is fetchable per its host's robots.txt.

        Caches one ``RobotFileParser`` per host. If robots.txt cannot be fetched/parsed we
        fail OPEN (allow) — consistent with standard crawler behavior when robots is absent.
        """
        parts = urlsplit(url)
        if not parts.scheme or not parts.netloc:
            return False

        host_key = f"{parts.scheme}://{parts.netloc}"
        if host_key not in self._robots:
            self._robots[host_key] = self._load_robots(host_key)

        parser = self._robots[host_key]
        if parser is None:
            # robots.txt unavailable -> allow (standard convention).
            return True
        return parser.can_fetch(_USER_AGENT, url)

    @staticmethod
    def _load_robots(host_key: str) -> RobotFileParser | None:
        """Fetch and parse ``{host}/robots.txt``; ``None`` if it can't be read."""
        parser = RobotFileParser()
        parser.set_url(f"{host_key}/robots.txt")
        try:
            parser.read()
        except (urllib.error.URLError, OSError, ValueError) as exc:
            logger.debug("research: could not read robots.txt for %s: %s", host_key, exc)
            return None
        return parser
