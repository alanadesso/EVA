"""Apify client + a single-page text fetcher for the research extractor.

Apify *actors* render JS-heavy pages and return structured dataset items. We use the
synchronous endpoint ``/v2/acts/{actor_id}/run-sync-get-dataset-items`` which runs the
actor and returns its dataset (a JSON list) in one HTTP call — no polling.

Confirmed against the Apify docs (2026):
- Endpoint: ``POST https://api.apify.com/v2/acts/{actor_id}/run-sync-get-dataset-items``
  (``actor_id`` may be the tilde form, e.g. ``apify~website-content-crawler``).
- Auth: ``Authorization: Bearer {token}`` header (v2 standard; ``?token=`` also works).
- Request body = the actor run input JSON (passed to the actor as ``INPUT``).
- ``apify/website-content-crawler`` input fields: ``startUrls`` (list of ``{"url": ...}``),
  ``maxCrawlPages`` (cap; we set 1 for a single page), ``crawlerType`` (one of
  ``playwright:adaptive``/``playwright:firefox``/``playwright:chrome``/``cheerio``/``jsdom``).
- Each output dataset item carries ``text`` (plain text) and ``markdown`` (rich) of the page.

DEFENSIVE BY DESIGN: every HTTP/parse failure degrades to ``[]`` / ``None`` (logged), so a
flaky actor never aborts an ingestion pass. The only hard error is a missing token, which
is a configuration mistake the caller should see.

COST: Apify is on the FREE plan — calling these helpers consumes credits. They are only
reached when ``settings.apify_research_enabled`` is on (see ``fetch_page_text``).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from eva_api.settings import Settings

logger = logging.getLogger(__name__)

_API_BASE = "https://api.apify.com/v2"

# --- Tunable actor configuration (module constants so they're easy to change) ----------
# Lightweight content-render actor: navigates a page and returns its main text/markdown.
WEBSITE_CONTENT_CRAWLER_ACTOR = "apify~website-content-crawler"
# JS-heavy event sites (luganoeventi.ch, LAC, ...) need a real browser to render listings;
# a plain HTTP crawler (cheerio/jsdom) would reproduce the empty-HTML problem we're solving.
# "playwright:adaptive" renders with a browser but falls back to plain HTTP when it can,
# keeping FREE-plan credit use down.
DEFAULT_CRAWLER_TYPE = "playwright:adaptive"

# Output fields that may hold the rendered page content, in preference order.
_CONTENT_FIELDS = ("text", "markdown")

_DEFAULT_TIMEOUT_SECONDS = 120.0


class ApifyTokenError(RuntimeError):
    """Raised when an Apify call is attempted without a configured API token."""


class ApifyClient:
    """Thin client over the Apify v2 synchronous actor-run endpoint.

    Holds the API token (from ``settings.apify_default_key``). Network/parse errors are
    swallowed into ``[]`` so callers can degrade gracefully; only a missing token raises.
    """

    def __init__(self, token: str | None) -> None:
        self._token = token

    @classmethod
    def from_settings(cls, settings: Settings) -> ApifyClient:
        return cls(settings.apify_default_key)

    def run_actor_get_items(
        self,
        actor_id: str,
        run_input: dict[str, Any],
        *,
        timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    ) -> list[dict[str, Any]]:
        """Run ``actor_id`` synchronously with ``run_input`` and return its dataset items.

        POSTs to ``/v2/acts/{actor_id}/run-sync-get-dataset-items`` with the run input as
        the JSON body and ``Authorization: Bearer {token}``. Returns the dataset (a list of
        item dicts), or ``[]`` on any HTTP/parse failure. Raises :class:`ApifyTokenError`
        only when no token is configured (a setup error, not a runtime degradation).
        """
        if not self._token:
            raise ApifyTokenError(
                "apify_default_key is not set; configure APIFY_DEFAULT_KEY before calling "
                "Apify actors."
            )

        url = f"{_API_BASE}/acts/{actor_id}/run-sync-get-dataset-items"
        try:
            response = httpx.post(
                url,
                json=run_input,
                headers={"Authorization": f"Bearer {self._token}"},
                timeout=timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:  # noqa: BLE001 — defensive: degrade to no items.
            logger.warning("apify: actor %s run failed: %s", actor_id, exc)
            return []

        if not isinstance(payload, list):
            logger.warning(
                "apify: actor %s returned a non-list dataset (%s); ignoring.",
                actor_id,
                type(payload).__name__,
            )
            return []
        # Keep only dict items; the dataset is documented as a list of objects.
        return [item for item in payload if isinstance(item, dict)]


def fetch_page_text(url: str, settings: Settings) -> str | None:
    """Render a SINGLE ``url`` via Apify and return its main text/markdown, else ``None``.

    Returns ``None`` when no Apify token is configured (caller should fall back to the raw
    HTTP fetch), and ``None`` on any actor/parse failure. Crawls exactly one page
    (``maxCrawlPages=1``) to keep FREE-plan credit use minimal.
    """
    if not settings.apify_default_key:
        return None

    client = ApifyClient.from_settings(settings)
    run_input: dict[str, Any] = {
        "startUrls": [{"url": url}],
        "maxCrawlPages": 1,
        "crawlerType": DEFAULT_CRAWLER_TYPE,
    }

    items = client.run_actor_get_items(WEBSITE_CONTENT_CRAWLER_ACTOR, run_input)
    if not items:
        logger.info("apify: no dataset items rendered for %s", url)
        return None

    return _first_content(items[0])


def _first_content(item: dict[str, Any]) -> str | None:
    """Return the first non-empty content field (``text`` then ``markdown``) of an item."""
    for field in _CONTENT_FIELDS:
        value = item.get(field)
        if isinstance(value, str) and value.strip():
            return value
    return None
