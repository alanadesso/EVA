"""Deduplication tests — multi-source events collapse to one canonical record.

CLAUDE.md: one canonical event per real event, with every source-link preserved.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from eva_api.dedup import dedupe
from eva_api.models import Event, EventCategory, EventSource, Venue


def _venue(
    name: str, *, lat: float = 46.0, lon: float = 8.95, city: str | None = "Lugano"
) -> Venue:
    return Venue(name=name, latitude=lat, longitude=lon, city=city)


def _event(
    title: str,
    *,
    venue: Venue | None = None,
    starts_at: datetime | None = None,
    source_name: str = "research",
    source_url: str = "https://example.com/a",
    description: str | None = None,
) -> Event:
    return Event(
        title=title,
        description=description,
        category=EventCategory.MUSIC,
        starts_at=starts_at or (datetime.now(UTC) + timedelta(days=7, hours=20)),
        venue=venue or _venue("LAC"),
        sources=[EventSource(name=source_name, url=source_url)],
    )


def test_dedupe_merges_same_event_from_two_sources() -> None:
    """Two events, same date + close-enough titles + same venue -> ONE canonical record."""
    when = datetime.now(UTC) + timedelta(days=10)
    venue = _venue("LAC Lugano Arte e Cultura")
    a = _event(
        "OSI — Symphony Night",
        venue=venue,
        starts_at=when,
        source_name="ticketmaster",
        source_url="https://www.ticketmaster.com/event/osi-symphony",
    )
    b = _event(
        "Symphony Night with OSI",
        venue=venue,
        starts_at=when,
        source_name="eventfrog",
        source_url="https://www.eventfrog.ch/event/osi-symphony",
    )

    out = dedupe([a, b])
    assert len(out) == 1
    canonical = out[0]
    urls = {str(s.url) for s in canonical.sources}
    assert urls == {
        "https://www.ticketmaster.com/event/osi-symphony",
        "https://www.eventfrog.ch/event/osi-symphony",
    }


def test_dedupe_preserves_non_duplicates() -> None:
    """Different events stay independent and keep their input order."""
    a = _event("Jazz Vespers", source_url="https://example.com/jazz")
    b = _event(
        "Techno All-Nighter",
        venue=_venue("Livello 11", lat=46.0050, lon=8.9530),
        source_url="https://example.com/techno",
    )
    c = _event(
        "Theatre: Bodies in Transit",
        venue=_venue("Studio Foce", lat=46.0102, lon=8.9603),
        source_url="https://example.com/foce",
    )

    out = dedupe([a, b, c])
    assert [e.title for e in out] == [
        "Jazz Vespers",
        "Techno All-Nighter",
        "Theatre: Bodies in Transit",
    ]


def test_dedupe_picks_highest_priority_canonical() -> None:
    """Source-authority order: ticketmaster > eventfrog > research."""
    when = datetime.now(UTC) + timedelta(days=5)
    venue = _venue("LAC Lugano Arte e Cultura")
    research = _event(
        "OSI Symphony",
        venue=venue,
        starts_at=when,
        source_name="research",
        source_url="https://lac.example/agenda",
        description="short",
    )
    eventfrog = _event(
        "OSI Symphony Night",
        venue=venue,
        starts_at=when,
        source_name="eventfrog",
        source_url="https://eventfrog.example/osi",
        description="a longer eventfrog description",
    )
    ticketmaster = _event(
        "OSI Symphony Concert",
        venue=venue,
        starts_at=when,
        source_name="ticketmaster",
        source_url="https://ticketmaster.example/osi",
        description="ticketmaster description",
    )

    out = dedupe([research, eventfrog, ticketmaster])
    assert len(out) == 1
    canonical = out[0]
    # Canonical record's PRIMARY source is the highest-priority one.
    assert canonical.sources[0].name == "ticketmaster"
    # All three sources are preserved.
    assert {s.name for s in canonical.sources} == {"ticketmaster", "eventfrog", "research"}
    # Longest title across the matched set is kept.
    assert canonical.title == "OSI Symphony Concert"
    # Longest description wins.
    assert canonical.description == "a longer eventfrog description"


def test_dedupe_uses_geo_when_venue_names_differ() -> None:
    """Same date + similar title + venues with close coords (<=0.2km) -> merged."""
    when = datetime.now(UTC) + timedelta(days=3)
    a = _event(
        "Open-Air Opening Concert",
        venue=_venue("Parco Ciani", lat=46.0066, lon=8.9586),
        starts_at=when,
        source_name="eventfrog",
        source_url="https://eventfrog.example/parco-ciani-opening",
    )
    # Same square, different reported name, ~100m away.
    b = _event(
        "Open-Air Opening Concert",
        venue=_venue("Lugano Lakefront", lat=46.0075, lon=8.9586),
        starts_at=when,
        source_name="research",
        source_url="https://research.example/lakefront-opening",
    )
    out = dedupe([a, b])
    assert len(out) == 1
    # eventfrog outranks research as the primary source.
    assert out[0].sources[0].name == "eventfrog"


def test_dedupe_does_not_merge_different_days() -> None:
    """Blocking keys are (city, day) — different days never collapse."""
    venue = _venue("LAC")
    today = datetime.now(UTC) + timedelta(days=5, hours=20)
    tomorrow = today + timedelta(days=1)
    a = _event("OSI Symphony", venue=venue, starts_at=today)
    b = _event("OSI Symphony", venue=venue, starts_at=tomorrow)
    out = dedupe([a, b])
    assert len(out) == 2
