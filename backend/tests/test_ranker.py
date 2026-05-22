"""Tests for the deterministic content-based ranker (pure, no I/O)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from eva_api.models.event import Event, EventCategory, EventSource
from eva_api.models.query import EventQuery
from eva_api.models.venue import Venue
from eva_api.ranking import rank_events

_SOURCE = EventSource(name="test", url="https://example.com/e")


def _event(
    title: str,
    category: EventCategory,
    *,
    days_out: int = 10,
    lat: float | None = None,
    lon: float | None = None,
) -> Event:
    venue = Venue(name=f"{title} Venue", latitude=lat, longitude=lon)
    return Event(
        title=title,
        category=category,
        starts_at=datetime.now(UTC) + timedelta(days=days_out),
        venue=venue,
        sources=[_SOURCE],
    )


def test_category_match_ranks_above_non_match() -> None:
    match = _event("Jazz", EventCategory.MUSIC, days_out=20)
    non_match = _event("Hockey", EventCategory.SPORTS, days_out=5)
    query = EventQuery(categories=[EventCategory.MUSIC])

    ranked = rank_events([non_match, match], query)
    assert ranked[0].title == "Jazz"


def test_sooner_events_rank_above_later_within_same_category() -> None:
    soon = _event("Soon", EventCategory.MUSIC, days_out=2)
    later = _event("Later", EventCategory.MUSIC, days_out=40)
    query = EventQuery(categories=[EventCategory.MUSIC])

    ranked = rank_events([later, soon], query)
    assert [e.title for e in ranked] == ["Soon", "Later"]


def test_sooner_is_better_with_no_date_and_no_category() -> None:
    soon = _event("Soon", EventCategory.ART, days_out=1)
    later = _event("Later", EventCategory.ART, days_out=30)
    query = EventQuery()  # no categories, no date_from

    ranked = rank_events([later, soon], query)
    assert [e.title for e in ranked] == ["Soon", "Later"]


def test_closer_venue_ranks_higher_with_reference_point() -> None:
    # Lugano reference; "near" is right on it, "far" is ~hundreds of km away.
    near = _event("Near", EventCategory.MUSIC, days_out=10, lat=46.0037, lon=8.9511)
    far = _event("Far", EventCategory.MUSIC, days_out=10, lat=52.52, lon=13.405)
    query = EventQuery(categories=[EventCategory.MUSIC])

    ranked = rank_events([far, near], query, reference_point=(46.0037, 8.9511))
    assert ranked[0].title == "Near"


def test_deterministic_same_inputs_same_output() -> None:
    events = [
        _event("A", EventCategory.MUSIC, days_out=5),
        _event("B", EventCategory.SPORTS, days_out=3),
        _event("C", EventCategory.MUSIC, days_out=15),
    ]
    query = EventQuery(categories=[EventCategory.MUSIC])

    first = [e.id for e in rank_events(events, query)]
    second = [e.id for e in rank_events(events, query)]
    assert first == second


def test_ranking_does_not_add_or_drop_events() -> None:
    events = [
        _event("A", EventCategory.MUSIC, days_out=5),
        _event("B", EventCategory.SPORTS, days_out=3),
    ]
    query = EventQuery(categories=[EventCategory.MUSIC])
    ranked = rank_events(events, query)
    assert {e.id for e in ranked} == {e.id for e in events}
    assert len(ranked) == len(events)
