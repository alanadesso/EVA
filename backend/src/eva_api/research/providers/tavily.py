"""Tavily web-search provider.

Wires the Tavily Search API (https://docs.tavily.com) into the venue-profiling research
seam as a :class:`~eva_api.research.sources.WebSearchProvider`. Each search result becomes
a public, attributable :class:`~eva_api.research.sources.Signal` linked back to its source
URL — upholding the CLAUDE.md rules: public data only, attribution mandatory, never
fabricate (network/parse errors degrade to ``[]``).

Confirmed request contract (https://docs.tavily.com):
- ``POST https://api.tavily.com/search``
- API key is sent in an ``Authorization: Bearer <key>`` header (not the JSON body).
- JSON body params: ``query`` (required), ``max_results``, ``search_depth``.
- Response: ``{"results": [{"title", "url", "content", ...}, ...]}``.
"""

from __future__ import annotations

import logging

import httpx
from pydantic import HttpUrl, TypeAdapter, ValidationError

from eva_api.models.venue_profile import ProfileSource
from eva_api.research.sources import NullWebSearchProvider, Signal, WebSearchProvider
from eva_api.settings import Settings

logger = logging.getLogger(__name__)

_TAVILY_SEARCH_URL = "https://api.tavily.com/search"
_HTTP_TIMEOUT_SECONDS = 15.0
_DEFAULT_MAX_RESULTS = 5
_DEFAULT_SEARCH_DEPTH = "basic"

# Reused validator instance — validates that a result carries a usable absolute URL.
_URL_ADAPTER: TypeAdapter[HttpUrl] = TypeAdapter(HttpUrl)


class TavilyWebSearchProvider:
    """A :class:`WebSearchProvider` backed by the Tavily Search API.

    Returns public, attributable snippets only. Results without a usable URL are skipped
    (attribution is mandatory), and any network/parse failure degrades to ``[]`` so the
    profiling seam never crashes and never fabricates.
    """

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def search(self, query: str) -> list[Signal]:
        try:
            with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
                resp = client.post(
                    _TAVILY_SEARCH_URL,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json={
                        "query": query,
                        "max_results": _DEFAULT_MAX_RESULTS,
                        "search_depth": _DEFAULT_SEARCH_DEPTH,
                    },
                )
                resp.raise_for_status()
                results = resp.json().get("results", [])
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Tavily web search failed for query=%r: %s", query, exc)
            return []

        if not isinstance(results, list):
            logger.warning("Tavily web search returned non-list results for query=%r", query)
            return []

        signals: list[Signal] = []
        for result in results:
            if not isinstance(result, dict):
                continue
            raw_url = result.get("url")
            try:
                validated_url = _URL_ADAPTER.validate_python(raw_url)
            except ValidationError:
                # Skip results without a usable URL — attribution is mandatory.
                continue

            title = (result.get("title") or "").strip()
            content = (result.get("content") or "").strip()
            text = f"{title}. {content}".strip()
            if not text or text == ".":
                continue

            signals.append(
                Signal(
                    source=ProfileSource(name="web", url=validated_url),
                    text=text,
                )
            )
        return signals


def get_web_search_provider(settings: Settings) -> WebSearchProvider:
    """Return a real provider when a Tavily key is configured, else the null provider.

    Keeps the choice of backend in one place so callers can default to a configured
    provider while staying fully injectable.
    """

    if settings.tavily_api_key:
        return TavilyWebSearchProvider(settings.tavily_api_key)
    logger.info("No Tavily API key configured; using NullWebSearchProvider.")
    return NullWebSearchProvider()
