"""Offline tests for the web-research source adapter.

No network: ``extract_events_from_page`` is monkeypatched to return canned candidates and
robots fetching is monkeypatched. Encodes the CLAUDE.md guardrails:
- only CONFIDENT candidates surface to the live shortlist (needs_review excluded);
- emitted events stay source-linked (EventSource.url present);
- a page that raises is skipped, others still return;
- the TTL cache prevents re-extraction within the window;
- a robots-disallowed URL is skipped.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from eva_api.adapters import research_adapter
from eva_api.adapters.research_adapter import ResearchAdapter
from eva_api.models.event import Event, EventCategory, EventSource
from eva_api.models.venue import Venue
from eva_api.research.extractor import CandidateEvent
from eva_api.settings import Settings

_PAGE_A = "https://venue-a.example/program"
_PAGE_B = "https://venue-b.example/agenda"


def _candidate(title: str, url: str, *, needs_review: bool) -> CandidateEvent:
    event = Event(
        title=title,
        category=EventCategory.MUSIC,
        starts_at=datetime(2099, 6, 1, 20, 0, tzinfo=UTC),
        venue=Venue(name="Some Venue"),
        sources=[EventSource(name="research", url=url)],
    )
    return CandidateEvent(
        event=event,
        confidence=0.2 if needs_review else 0.9,
        raw_snapshot="<html>snapshot</html>",
        needs_review=needs_review,
    )


@pytest.fixture(autouse=True)
def _allow_all_robots(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default: robots.txt allows everything (no network)."""
    monkeypatch.setattr(ResearchAdapter, "_robots_allows", lambda self, url: True)


def _adapter(urls: list[str], **kwargs: object) -> ResearchAdapter:
    return ResearchAdapter(urls, settings=Settings(aihub_api_key="test-key"), **kwargs)


async def _fetch(adapter: ResearchAdapter) -> list[Event]:
    return await adapter.fetch(latitude=46.0, longitude=9.0, radius_km=20, window_days=60)


@pytest.mark.anyio
async def test_only_confident_events_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_extract(url: str, settings: Settings) -> list[CandidateEvent]:
        return [
            _candidate("Confident Show", url, needs_review=False),
            _candidate("Maybe Show", url, needs_review=True),
        ]

    monkeypatch.setattr(research_adapter, "extract_events_from_page", fake_extract)

    events = await _fetch(_adapter([_PAGE_A]))

    assert len(events) == 1
    assert events[0].title == "Confident Show"
    # Source-link invariant preserved.
    assert events[0].sources[0].name == "research"
    assert str(events[0].sources[0].url) == _PAGE_A


@pytest.mark.anyio
async def test_failing_page_is_skipped_others_return(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_extract(url: str, settings: Settings) -> list[CandidateEvent]:
        if url == _PAGE_A:
            raise RuntimeError("boom")
        return [_candidate("Good Event", url, needs_review=False)]

    monkeypatch.setattr(research_adapter, "extract_events_from_page", fake_extract)

    events = await _fetch(_adapter([_PAGE_A, _PAGE_B]))

    # Page A blew up; page B still returns its confident event.
    assert [e.title for e in events] == ["Good Event"]
    assert str(events[0].sources[0].url) == _PAGE_B


@pytest.mark.anyio
async def test_ttl_cache_prevents_second_extraction(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    async def fake_extract(url: str, settings: Settings) -> list[CandidateEvent]:
        calls.append(url)
        return [_candidate("Cached Event", url, needs_review=False)]

    monkeypatch.setattr(research_adapter, "extract_events_from_page", fake_extract)

    adapter = _adapter([_PAGE_A])
    first = await _fetch(adapter)
    second = await _fetch(adapter)

    assert len(first) == 1
    assert second == first  # served from cache
    assert calls == [_PAGE_A]  # extracted exactly once within the TTL window


@pytest.mark.anyio
async def test_robots_disallowed_url_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        ResearchAdapter, "_robots_allows", lambda self, url: url != _PAGE_A
    )

    extracted: list[str] = []

    async def fake_extract(url: str, settings: Settings) -> list[CandidateEvent]:
        extracted.append(url)
        return [_candidate("Allowed Event", url, needs_review=False)]

    monkeypatch.setattr(research_adapter, "extract_events_from_page", fake_extract)

    events = await _fetch(_adapter([_PAGE_A, _PAGE_B]))

    # Disallowed page A never reaches extraction; allowed page B does.
    assert extracted == [_PAGE_B]
    assert [e.title for e in events] == ["Allowed Event"]


@pytest.mark.anyio
async def test_max_pages_caps_fetched_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    extracted: list[str] = []

    async def fake_extract(url: str, settings: Settings) -> list[CandidateEvent]:
        extracted.append(url)
        return []

    monkeypatch.setattr(research_adapter, "extract_events_from_page", fake_extract)

    await _fetch(_adapter([_PAGE_A, _PAGE_B], max_pages=1))

    assert extracted == [_PAGE_A]
