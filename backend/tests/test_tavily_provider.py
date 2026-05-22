"""Offline tests for the Tavily web-search provider and its factory.

No network: the Tavily endpoint is mocked with ``respx``. These tests verify that real
search results become attributed :class:`Signal`s (``name == "web"`` + source URL), that a
result lacking a usable URL is skipped (attribution is mandatory), and that the factory
selects the real provider only when a key is configured.
"""

from __future__ import annotations

import httpx
import respx

from eva_api.research.providers import get_web_search_provider
from eva_api.research.providers.tavily import (
    _TAVILY_SEARCH_URL,
    TavilyWebSearchProvider,
)
from eva_api.research.sources import NullWebSearchProvider
from eva_api.settings import Settings

_PAYLOAD = {
    "results": [
        {
            "title": "Test Jazz Bar in Lugano",
            "content": "A cozy jazz bar with live music on weekends.",
            "url": "https://example.com/jazz-bar",
        },
        {
            # No usable URL -> must be skipped (attribution is mandatory).
            "title": "Mystery listing",
            "content": "No link here.",
        },
    ]
}


@respx.mock
def test_tavily_builds_attributed_signals_and_skips_urlless_result() -> None:
    route = respx.post(_TAVILY_SEARCH_URL).mock(
        return_value=httpx.Response(200, json=_PAYLOAD)
    )

    provider = TavilyWebSearchProvider(api_key="tvly-test-key")
    signals = provider.search("Test Jazz Bar Lugano venue")

    assert route.called
    # The api key is sent as a Bearer header, not in the body.
    request = route.calls.last.request
    assert request.headers["Authorization"] == "Bearer tvly-test-key"

    # Only the result with a usable URL survives.
    assert len(signals) == 1
    signal = signals[0]
    assert signal.source.name == "web"
    assert str(signal.source.url) == "https://example.com/jazz-bar"
    assert signal.text == (
        "Test Jazz Bar in Lugano. A cozy jazz bar with live music on weekends."
    )


@respx.mock
def test_tavily_network_error_degrades_to_empty() -> None:
    respx.post(_TAVILY_SEARCH_URL).mock(side_effect=httpx.ConnectError("boom"))

    provider = TavilyWebSearchProvider(api_key="tvly-test-key")
    assert provider.search("anything") == []


@respx.mock
def test_tavily_http_error_degrades_to_empty() -> None:
    respx.post(_TAVILY_SEARCH_URL).mock(return_value=httpx.Response(500))

    provider = TavilyWebSearchProvider(api_key="tvly-test-key")
    assert provider.search("anything") == []


def _settings(*, tavily_api_key: str | None) -> Settings:
    return Settings(
        aihub_api_key=None,
        google_maps_api_key=None,
        reddit_client_id=None,
        reddit_client_secret=None,
        reddit_user_agent=None,
        tavily_api_key=tavily_api_key,
    )


def test_factory_returns_tavily_when_key_set() -> None:
    provider = get_web_search_provider(_settings(tavily_api_key="tvly-test-key"))
    assert isinstance(provider, TavilyWebSearchProvider)


def test_factory_returns_null_when_key_absent() -> None:
    provider = get_web_search_provider(_settings(tavily_api_key=None))
    assert isinstance(provider, NullWebSearchProvider)
