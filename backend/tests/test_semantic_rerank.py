"""Semantic LLM re-rank seam tests — offline, monkeypatched ``llm_chat``.

CLAUDE.md: the AI may reorder real events but must never fabricate. We pin that
behaviour here with three cases:

1. A canned id list (reverse order) flips the input order.
2. An LLM that raises is treated as a no-op (input order preserved).
3. Malformed JSON from the LLM is treated as a no-op (input order preserved).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from eva_api.models import Event, EventCategory, EventSource, Venue
from eva_api.ranking.ranker import semantic_rerank


def _event(title: str, *, days_ahead: int = 1) -> Event:
    return Event(
        title=title,
        category=EventCategory.MUSIC,
        starts_at=datetime.now(UTC) + timedelta(days=days_ahead),
        venue=Venue(name=f"Venue {title}", latitude=46.0, longitude=8.95, city="Lugano"),
        sources=[
            EventSource(name="seed", url="https://example.com/" + title.replace(" ", "-"))
        ],
    )


@pytest.fixture
def three_events() -> list[Event]:
    return [_event("Alpha"), _event("Bravo"), _event("Charlie")]


def test_semantic_rerank_reverses_with_canned_llm(three_events: list[Event]) -> None:
    """LLM returns the ids reversed -> result is reversed."""

    def canned(_prompt: str) -> str:
        return json.dumps([str(e.id) for e in reversed(three_events)])

    out = semantic_rerank(three_events, "anything", llm_chat=canned)
    assert [e.title for e in out] == ["Charlie", "Bravo", "Alpha"]


def test_semantic_rerank_swallows_llm_errors(three_events: list[Event]) -> None:
    """An LLM that raises must NOT break the endpoint — input order is preserved."""

    def boom(_prompt: str) -> str:
        raise RuntimeError("aihub down")

    out = semantic_rerank(three_events, "anything", llm_chat=boom)
    assert [e.title for e in out] == ["Alpha", "Bravo", "Charlie"]


def test_semantic_rerank_ignores_bad_json(three_events: list[Event]) -> None:
    """Malformed JSON is treated as a no-op."""

    def garbage(_prompt: str) -> str:
        return "not json at all { incomplete"

    out = semantic_rerank(three_events, "anything", llm_chat=garbage)
    assert [e.title for e in out] == ["Alpha", "Bravo", "Charlie"]


def test_semantic_rerank_drops_unknown_ids(three_events: list[Event]) -> None:
    """Ids the LLM made up are ignored; omitted ids fall through in original order."""

    valid_id = str(three_events[1].id)  # "Bravo"

    def partial(_prompt: str) -> str:
        return json.dumps(["00000000-0000-0000-0000-000000000000", valid_id])

    out = semantic_rerank(three_events, "anything", llm_chat=partial)
    # Bravo first (the only LLM-honoured id), then the others in their original order.
    assert [e.title for e in out] == ["Bravo", "Alpha", "Charlie"]


def test_semantic_rerank_empty_query_passthrough(three_events: list[Event]) -> None:
    """A blank query short-circuits before any LLM call."""

    def must_not_be_called(_prompt: str) -> str:
        raise AssertionError("LLM should not be invoked for blank queries")

    out = semantic_rerank(three_events, "  ", llm_chat=must_not_be_called)
    assert out == three_events
