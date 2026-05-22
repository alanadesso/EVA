"""Offline tests for the research/extraction agent.

The page fetch is respx-mocked and the LLM call is monkeypatched. Encodes the core
CLAUDE.md invariants: extracted events keep their source URL; no parseable events ->
``[]`` (never fabricate); low-confidence candidates land in the moderation queue.
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from eva_api.models.event import EventCategory
from eva_api.research import extractor, moderation
from eva_api.settings import Settings

_PAGE_URL = "https://venue.example/program"


def _settings() -> Settings:
    return Settings(aihub_api_key=None)


@pytest.fixture(autouse=True)
def _clear_moderation() -> None:
    moderation.clear()
    yield
    moderation.clear()


@respx.mock
@pytest.mark.anyio
async def test_extracts_one_event_with_page_source_url(monkeypatch: pytest.MonkeyPatch) -> None:
    respx.get(_PAGE_URL).mock(
        return_value=httpx.Response(200, html="<html>Jazz Night, 1 June 2099</html>")
    )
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

    candidates = await extractor.extract_events_from_page(_PAGE_URL, _settings())

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.event.title == "Jazz Night"
    assert candidate.event.category is EventCategory.MUSIC
    assert candidate.event.venue.name == "Blue Note Lugano"
    # Source-link invariant: the candidate links back to the page it was extracted from.
    assert candidate.event.sources[0].name == "research"
    assert str(candidate.event.sources[0].url) == _PAGE_URL
    assert candidate.raw_snapshot  # snapshot retained for reviewer verification
    # High confidence -> not flagged, not enqueued.
    assert candidate.needs_review is False
    assert moderation.pending() == []


@respx.mock
@pytest.mark.anyio
async def test_no_events_returns_empty_no_fabrication(monkeypatch: pytest.MonkeyPatch) -> None:
    respx.get(_PAGE_URL).mock(
        return_value=httpx.Response(200, html="<html>About us. No events listed.</html>")
    )
    monkeypatch.setattr(
        extractor.aihub, "chat", lambda prompt, settings=None: json.dumps({"events": []})
    )

    candidates = await extractor.extract_events_from_page(_PAGE_URL, _settings())
    assert candidates == []
    assert moderation.pending() == []


@respx.mock
@pytest.mark.anyio
async def test_low_confidence_candidate_enqueued_for_review(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    respx.get(_PAGE_URL).mock(
        return_value=httpx.Response(200, html="<html>Maybe a show sometime?</html>")
    )
    canned = json.dumps(
        {
            "events": [
                {
                    "title": "Possible Show",
                    "category": "theatre",
                    "starts_at": "2099-07-15T19:00:00Z",
                    "venue_name": None,
                    "confidence": 0.3,
                }
            ]
        }
    )
    monkeypatch.setattr(extractor.aihub, "chat", lambda prompt, settings=None: canned)

    candidates = await extractor.extract_events_from_page(_PAGE_URL, _settings())

    assert len(candidates) == 1
    assert candidates[0].needs_review is True
    pending = moderation.pending()
    assert len(pending) == 1
    assert pending[0].event.title == "Possible Show"


@respx.mock
@pytest.mark.anyio
async def test_network_error_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    respx.get(_PAGE_URL).mock(side_effect=httpx.ConnectError("boom"))

    def must_not_call(prompt: str, settings: Settings | None = None) -> str:  # pragma: no cover
        raise AssertionError("LLM must not be called when the fetch fails.")

    monkeypatch.setattr(extractor.aihub, "chat", must_not_call)

    candidates = await extractor.extract_events_from_page(_PAGE_URL, _settings())
    assert candidates == []


@respx.mock
@pytest.mark.anyio
async def test_event_without_date_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    respx.get(_PAGE_URL).mock(return_value=httpx.Response(200, html="<html>x</html>"))
    canned = json.dumps(
        {
            "events": [
                {
                    "title": "No Date Event",
                    "category": "music",
                    "starts_at": None,
                    "confidence": 0.9,
                }
            ]
        }
    )
    monkeypatch.setattr(extractor.aihub, "chat", lambda prompt, settings=None: canned)

    candidates = await extractor.extract_events_from_page(_PAGE_URL, _settings())
    # No trustworthy date -> skipped rather than fabricated.
    assert candidates == []
