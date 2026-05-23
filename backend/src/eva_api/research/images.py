"""Free-image fetcher for AI place cards.

Resolves a single best-effort photographic image for a venue/place query, with full
attribution. Two backends, in order:

1. **Wikimedia Commons** — keyless, the primary source. Uses the MediaWiki API's
   ``generator=search`` over the file namespace (``gsrnamespace=6``) so each match's
   ``imageinfo`` carries a usable URL plus ``extmetadata`` (Artist, LicenseShortName,
   DescriptionShortUrl). A descriptive ``User-Agent`` is REQUIRED by Wikimedia policy.
2. **Unsplash** — only when ``settings.unsplash_access_key`` is set. Optional fallback.

Final fallback: ``None`` — the frontend renders a category-tinted gradient placeholder.
Defensive: network/parse errors all degrade to ``None`` (logged), never crash the caller
and never invent an image.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from pydantic import HttpUrl, TypeAdapter, ValidationError

from eva_api.settings import Settings

logger = logging.getLogger(__name__)

_HTTP_TIMEOUT_SECONDS = 15.0
_WIKIMEDIA_API_URL = "https://commons.wikimedia.org/w/api.php"
_UNSPLASH_SEARCH_URL = "https://api.unsplash.com/search/photos"

_URL_ADAPTER: TypeAdapter[HttpUrl] = TypeAdapter(HttpUrl)


def _coerce_url(raw: Any) -> HttpUrl | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return _URL_ADAPTER.validate_python(raw)
    except ValidationError:
        return None


def _strip_html(value: Any) -> str:
    """Very light HTML strip for Wikimedia ``extmetadata`` (often wraps text in ``<a>``)."""

    if not isinstance(value, str):
        return ""
    text = value
    # Remove tags non-aggressively — extmetadata typically only contains <a>...</a>.
    out: list[str] = []
    in_tag = False
    for ch in text:
        if ch == "<":
            in_tag = True
            continue
        if ch == ">":
            in_tag = False
            continue
        if not in_tag:
            out.append(ch)
    return "".join(out).strip()


def _wikimedia_attribution(extmetadata: dict[str, Any], file_title: str | None) -> str:
    """Build a human-readable attribution string from Wikimedia ``extmetadata``."""

    def _field(key: str) -> str:
        return _strip_html((extmetadata.get(key) or {}).get("value"))

    artist = _field("Artist") or "Unknown author"
    licence = _field("LicenseShortName") or "Wikimedia Commons"
    descr_url = _field("DescriptionShortUrl")
    if not descr_url and file_title:
        descr_url = f"https://commons.wikimedia.org/wiki/{file_title.replace(' ', '_')}"
    parts = [artist, licence]
    suffix = " / ".join(p for p in parts if p)
    base = f"{suffix} via Wikimedia Commons"
    return f"{base} ({descr_url})" if descr_url else base


def _fetch_wikimedia(query: str, settings: Settings) -> dict[str, Any] | None:
    """Try the Wikimedia Commons primary backend. Returns ``{"url", "attribution"}`` or
    ``None`` on no-result / error."""

    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            resp = client.get(
                _WIKIMEDIA_API_URL,
                params={
                    "action": "query",
                    "format": "json",
                    "generator": "search",
                    "gsrsearch": query,
                    "gsrnamespace": "6",  # File: namespace only.
                    "gsrlimit": "3",
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata",
                    "iiurlwidth": "800",
                },
                headers={"User-Agent": settings.wikimedia_user_agent},
            )
            resp.raise_for_status()
            payload = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Wikimedia image fetch failed for query=%r: %s", query, exc)
        return None

    pages = (payload.get("query") or {}).get("pages") or {}
    if not isinstance(pages, dict) or not pages:
        return None

    # ``pages`` is keyed by pageid; iterate in stable order so tests are deterministic.
    for _pageid, page in sorted(pages.items(), key=lambda kv: str(kv[0])):
        if not isinstance(page, dict):
            continue
        infos = page.get("imageinfo") or []
        if not isinstance(infos, list) or not infos:
            continue
        info = infos[0]
        if not isinstance(info, dict):
            continue
        raw_url = info.get("thumburl") or info.get("url")
        url = _coerce_url(raw_url)
        if url is None:
            continue
        extmeta = info.get("extmetadata") if isinstance(info.get("extmetadata"), dict) else {}
        title = page.get("title") if isinstance(page.get("title"), str) else None
        attribution = _wikimedia_attribution(extmeta or {}, title)
        return {"url": url, "attribution": attribution}

    return None


def _fetch_unsplash(query: str, settings: Settings) -> dict[str, Any] | None:
    """Optional Unsplash fallback. ``None`` when no key, no result, or on error."""

    if not settings.unsplash_access_key:
        return None

    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            resp = client.get(
                _UNSPLASH_SEARCH_URL,
                params={"query": query, "per_page": "1"},
                headers={"Authorization": f"Client-ID {settings.unsplash_access_key}"},
            )
            resp.raise_for_status()
            payload = resp.json()
    except (httpx.HTTPError, ValueError) as exc:  # pragma: no cover - network
        logger.warning("Unsplash image fetch failed for query=%r: %s", query, exc)
        return None

    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list) or not results:
        return None

    first = results[0]
    if not isinstance(first, dict):
        return None
    urls = first.get("urls") if isinstance(first.get("urls"), dict) else {}
    url = _coerce_url((urls or {}).get("regular"))
    if url is None:
        return None

    user = first.get("user") if isinstance(first.get("user"), dict) else {}
    user_name = (user or {}).get("name") if isinstance((user or {}).get("name"), str) else None
    user_name = user_name or "an Unsplash photographer"
    links = first.get("links") if isinstance(first.get("links"), dict) else {}
    page_url = (links or {}).get("html") if isinstance((links or {}).get("html"), str) else None
    attribution = f"Photo by {user_name} on Unsplash"
    if page_url:
        attribution = f"{attribution} ({page_url})"
    return {"url": url, "attribution": attribution}


def fetch_free_image(query: str, settings: Settings) -> dict[str, Any] | None:
    """Resolve a single free image + attribution for ``query``, or ``None``.

    Tries Wikimedia Commons first (keyless, primary), then Unsplash (only when keyed).
    Defensive: any network/parse error degrades to ``None`` so a missing image never
    crashes the caller — the frontend then renders a category gradient placeholder.
    """

    if not query.strip():
        return None

    primary = _fetch_wikimedia(query, settings)
    if primary is not None:
        return primary
    return _fetch_unsplash(query, settings)
