"""Offline tests for the Apify scraping integration.

NO LIVE APIFY: the synchronous actor-run endpoint is respx-mocked, so these tests never
consume FREE-plan credits. Covers the client request shape, the single-page text fetcher,
the unset-token short-circuit, and that an injected Apify-style page fetcher flows through
the existing extractor producing a source-linked candidate.
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from eva_api.models.event import EventCategory
from eva_api.research import extractor, moderation
from eva_api.scraping import apify
from eva_api.scraping.apify import ApifyClient, ApifyTokenError, fetch_page_text
from eva_api.settings import Settings

# The endpoint the client POSTs to (tilde actor form). respx route is path-based.
_RUN_SYNC_URL = (
    f"https://api.apify.com/v2/acts/{apify.WEBSITE_CONTENT_CRAWLER_ACTOR}"
    "/run-sync-get-dataset-items"
)
_PAGE_URL = "https://venue.example/program"
_RENDERED_TEXT = "Jazz Night, 1 June 2099, Blue Note Lugano"


def _settings(*, key: str | None = "apify-token", enabled: bool = False) -> Settings:
    return Settings(
        apify_default_key=key,
        apify_research_enabled=enabled,
        aihub_api_key=None,
    )


@pytest.fixture(autouse=True)
def _clear_moderation() -> None:
    moderation.clear()
    yield
    moderation.clear()


@respx.mock
def test_run_actor_get_items_returns_dataset() -> None:
    route = respx.post(_RUN_SYNC_URL).mock(
        return_value=httpx.Response(200, json=[{"text": _RENDERED_TEXT, "url": _PAGE_URL}])
    )

    client = ApifyClient("apify-token")
    items = client.run_actor_get_items(
        apify.WEBSITE_CONTENT_CRAWLER_ACTOR, {"startUrls": [{"url": _PAGE_URL}]}
    )

    assert items == [{"text": _RENDERED_TEXT, "url": _PAGE_URL}]
    # Token is sent as a Bearer header (not in the body), and the body is the run input.
    request = route.calls.last.request
    assert request.headers["Authorization"] == "Bearer apify-token"
    assert json.loads(request.content) == {"startUrls": [{"url": _PAGE_URL}]}


@respx.mock
def test_fetch_page_text_returns_rendered_text() -> None:
    respx.post(_RUN_SYNC_URL).mock(
        return_value=httpx.Response(
            200, json=[{"text": _RENDERED_TEXT, "markdown": "# Jazz"}]
        )
    )

    text = fetch_page_text(_PAGE_URL, _settings())
    assert text == _RENDERED_TEXT


@respx.mock
def test_fetch_page_text_falls_back_to_markdown() -> None:
    respx.post(_RUN_SYNC_URL).mock(
        return_value=httpx.Response(200, json=[{"markdown": "# Jazz Night"}])
    )

    assert fetch_page_text(_PAGE_URL, _settings()) == "# Jazz Night"


def test_fetch_page_text_returns_none_without_key() -> None:
    # No network at all: with no token configured we short-circuit to None (raw-HTTP
    # fallback territory) before any Apify call.
    assert fetch_page_text(_PAGE_URL, _settings(key=None)) is None


@respx.mock
def test_run_actor_get_items_defensive_on_http_error() -> None:
    respx.post(_RUN_SYNC_URL).mock(return_value=httpx.Response(500, text="boom"))

    client = ApifyClient("apify-token")
    assert client.run_actor_get_items(apify.WEBSITE_CONTENT_CRAWLER_ACTOR, {}) == []


@respx.mock
def test_fetch_page_text_none_on_empty_dataset() -> None:
    respx.post(_RUN_SYNC_URL).mock(return_value=httpx.Response(200, json=[]))
    assert fetch_page_text(_PAGE_URL, _settings()) is None


def test_run_actor_missing_token_raises() -> None:
    with pytest.raises(ApifyTokenError):
        ApifyClient(None).run_actor_get_items(apify.WEBSITE_CONTENT_CRAWLER_ACTOR, {})


@pytest.mark.anyio
async def test_injected_page_fetcher_yields_source_linked_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An injected (Apify-style) fetcher's text flows through the unchanged extraction.

    The resulting candidate is still source-linked to the page (EventSource name/url),
    proving the injection point preserves the extract-never-fabricate invariants.
    """

    def fake_fetcher(url: str, settings: Settings) -> str | None:
        assert url == _PAGE_URL
        return _RENDERED_TEXT

    canned = json.dumps(
        {
            "events": [
                {
                    "title": "Jazz Night",
                    "category": "music",
                    "starts_at": "2099-06-01T20:00:00Z",
                    "ends_at": None,
                    "venue_name": "Blue Note Lugano",
                    "confidence": 0.9,
                }
            ]
        }
    )
    monkeypatch.setattr(extractor.aihub, "chat", lambda prompt, settings=None: canned)

    candidates = await extractor.extract_events_from_page(
        _PAGE_URL, _settings(), page_fetcher=fake_fetcher
    )

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.event.title == "Jazz Night"
    assert candidate.event.category is EventCategory.MUSIC
    # Source-link invariant preserved regardless of how the page text was obtained.
    assert candidate.event.sources[0].name == "research"
    assert str(candidate.event.sources[0].url) == _PAGE_URL
    assert candidate.needs_review is False


@pytest.mark.anyio
async def test_default_fetcher_uses_apify_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With Apify enabled + a key, the extractor's default path renders via Apify."""
    used: list[str] = []

    def fake_fetch_page_text(url: str, settings: Settings) -> str | None:
        used.append(url)
        return _RENDERED_TEXT

    # The extractor lazily does ``from eva_api.scraping import fetch_page_text``, so patch
    # the name in the scraping package namespace.
    monkeypatch.setattr("eva_api.scraping.fetch_page_text", fake_fetch_page_text)
    canned = json.dumps({"events": []})
    monkeypatch.setattr(extractor.aihub, "chat", lambda prompt, settings=None: canned)

    await extractor.extract_events_from_page(
        _PAGE_URL, _settings(key="apify-token", enabled=True)
    )

    assert used == [_PAGE_URL]
