"""Public-signal gatherers for venue profiling.

Each gatherer returns a list of small, attributable :class:`Signal` snippets. A signal
carries a :class:`ProfileSource` (name + real URL) and the public text we read, so every
claim in a downstream profile is traceable to public data.

Compliance rules (CLAUDE.md):
- **Public data only.** No scraping of social/biometric feeds. Reddit is read via the
  official OAuth API (and degrades to ``[]`` when no app credentials are configured);
  Instagram/Facebook feeds are never read here.
- **Defensive.** Network/parse errors degrade to ``[]`` and are logged — profiling must
  never crash the caller, and a failed gather simply contributes no signal.
- **Never fabricate.** When a source is unavailable, return ``[]`` — never invent text.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import httpx
from pydantic import HttpUrl, TypeAdapter

from eva_api.models.venue import Venue
from eva_api.models.venue_profile import ProfileSource
from eva_api.settings import Settings

logger = logging.getLogger(__name__)

_HTTP_TIMEOUT_SECONDS = 15.0
_URL = TypeAdapter(HttpUrl)


@dataclass(frozen=True)
class Signal:
    """A single public, attributable snippet feeding a venue profile."""

    source: ProfileSource
    text: str


# --------------------------------------------------------------------------------------
# Reddit — official API only (OAuth client-credentials). Never scrapes.
# --------------------------------------------------------------------------------------
def reddit_mentions(venue: Venue, settings: Settings) -> list[Signal]:
    """Search the official Reddit API for public mentions of ``venue``.

    Guarded: if Reddit app credentials are not configured, returns ``[]`` (we never fall
    back to scraping). Uses OAuth2 client-credentials with a descriptive user-agent, per
    Reddit API rules. Live behaviour is intentionally untested in CI.
    """

    if not (
        settings.reddit_client_id and settings.reddit_client_secret and settings.reddit_user_agent
    ):
        logger.info("Reddit credentials absent; skipping Reddit gather for %s", venue.name)
        return []

    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            token_resp = client.post(
                "https://www.reddit.com/api/v1/access_token",
                auth=(settings.reddit_client_id, settings.reddit_client_secret),
                data={"grant_type": "client_credentials"},
                headers={"User-Agent": settings.reddit_user_agent},
            )
            token_resp.raise_for_status()
            access_token = token_resp.json()["access_token"]

            search_resp = client.get(
                "https://oauth.reddit.com/search",
                params={"q": venue.name, "limit": 10, "sort": "relevance"},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "User-Agent": settings.reddit_user_agent,
                },
            )
            search_resp.raise_for_status()
            children = search_resp.json().get("data", {}).get("children", [])
    except (httpx.HTTPError, KeyError, ValueError) as exc:  # pragma: no cover - network
        logger.warning("Reddit gather failed for %s: %s", venue.name, exc)
        return []

    signals: list[Signal] = []
    for child in children:  # pragma: no cover - network
        post = child.get("data", {})
        text = " ".join(part for part in (post.get("title"), post.get("selftext")) if part).strip()
        permalink = post.get("permalink")
        if not text or not permalink:
            continue
        signals.append(
            Signal(
                source=ProfileSource(
                    name="reddit",
                    url=_URL.validate_python(f"https://www.reddit.com{permalink}"),
                ),
                text=text,
            )
        )
    return signals


# --------------------------------------------------------------------------------------
# Google Maps — Places Details (types + reviews). Public business data.
# --------------------------------------------------------------------------------------
def google_maps_signals(venue: Venue, settings: Settings) -> list[Signal]:
    """Fetch public Google Places details (category types + reviews) for ``venue``.

    Guarded: requires both an API key and a ``place_id`` (the canonical venue key); else
    returns ``[]``. Defensive against network/parse errors.
    """

    if not (settings.google_maps_api_key and venue.place_id):
        logger.info("Google Maps gather skipped for %s (api_key or place_id missing)", venue.name)
        return []

    listing_url = _URL.validate_python(
        f"https://www.google.com/maps/place/?q=place_id:{venue.place_id}"
    )

    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            resp = client.get(
                "https://maps.googleapis.com/maps/api/place/details/json",
                params={
                    "place_id": venue.place_id,
                    "fields": "name,types,reviews,editorial_summary",
                    "key": settings.google_maps_api_key,
                },
            )
            resp.raise_for_status()
            result = resp.json().get("result", {})
    except (httpx.HTTPError, ValueError) as exc:  # pragma: no cover - network
        logger.warning("Google Maps gather failed for %s: %s", venue.name, exc)
        return []

    signals: list[Signal] = []

    types = result.get("types") or []
    if types:
        signals.append(
            Signal(
                source=ProfileSource(name="google_maps", url=listing_url),
                text=f"Google Maps categories: {', '.join(types)}.",
            )
        )

    summary = (result.get("editorial_summary") or {}).get("overview")
    if summary:
        signals.append(
            Signal(
                source=ProfileSource(name="google_maps", url=listing_url),
                text=summary,
            )
        )

    for review in result.get("reviews") or []:
        review_text = (review.get("text") or "").strip()
        if review_text:
            signals.append(
                Signal(
                    source=ProfileSource(name="google_maps", url=listing_url),
                    text=review_text,
                )
            )

    return signals


# --------------------------------------------------------------------------------------
# Web mentions — pluggable. No WebSearch tool is available to the Python app at runtime.
# --------------------------------------------------------------------------------------
@runtime_checkable
class WebSearchProvider(Protocol):
    """Pluggable web-search interface.

    A real provider (a search API, or a service exposing one) is wired in later. It must
    return public, attributable snippets — never fabricated text.
    """

    def search(self, query: str) -> list[Signal]: ...


class NullWebSearchProvider:
    """Default provider that returns no signals.

    The Python application has **no** Claude WebSearch tool available at runtime, so the
    default cannot perform real searches. Returning ``[]`` (rather than inventing results)
    upholds the never-fabricate rule. Inject a real :class:`WebSearchProvider` when a
    search backend is available.
    """

    def search(self, query: str) -> list[Signal]:  # noqa: D102 - see class docstring
        logger.info("NullWebSearchProvider: no web search backend configured; query=%r", query)
        return []


def web_mentions(
    venue: Venue,
    query: str,
    *,
    provider: WebSearchProvider | None = None,
) -> list[Signal]:
    """Gather public web mentions for ``venue`` via the injected search provider.

    Defaults to :class:`NullWebSearchProvider` (returns ``[]``) so the seam never
    fabricates results in the absence of a real backend.
    """

    provider = provider or NullWebSearchProvider()
    try:
        return provider.search(query)
    except Exception as exc:  # pragma: no cover - provider-specific
        logger.warning("Web search provider failed for %s: %s", venue.name, exc)
        return []
