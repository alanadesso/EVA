"""Dedup v1 — collapse multi-source duplicates into one canonical :class:`Event`.

Pipeline (CLAUDE.md "Deduplication (critical)"):

1. **Block** candidates on (lowercased city OR "") + the calendar day (UTC) of
   ``starts_at`` — only events in the same block can match.
2. **Pair-compare** within each block:
   * Title similarity via ``rapidfuzz.fuzz.token_set_ratio`` >= 85.
   * AND (same venue name case-insensitive OR both venues have lat/lon and the
     haversine distance is <= 0.2 km).
3. **Merge** matched events into the highest-priority canonical record (source-authority
   order: ``ticketmaster`` > ``eventfrog`` > ``predicthq`` > ``songkick`` > ``bandsintown``
   > ``research`` > anything else). The merged record keeps every distinct source URL,
   and prefers the longest title / description across the matched set.

Pure function, no I/O. For events with no detected duplicate the input order is preserved
exactly, which keeps downstream ranking stable when there is nothing to merge.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from rapidfuzz import fuzz

from eva_api.models import Event, EventSource

# --- Tunables ----------------------------------------------------------------------

# Token-set ratio threshold for title similarity. token_set treats word order and
# duplicate tokens forgivingly, which is exactly what we want for the same event
# titled "OSI — Symphony Night" vs "Symphony Night | OSI".
_TITLE_SIMILARITY_THRESHOLD: float = 85.0

# Geographic match threshold for venue dedup when names differ but coords are close
# (e.g. one source reports the hall, another the building). 0.2 km ≈ same block.
_VENUE_DISTANCE_KM: float = 0.2

# Source authority — earliest wins. Anything outside this list is appended last.
_SOURCE_PRIORITY: tuple[str, ...] = (
    "ticketmaster",
    "eventfrog",
    "predicthq",
    "songkick",
    "bandsintown",
    "research",
)

_EARTH_RADIUS_KM = 6371.0


# --- Public entry point ------------------------------------------------------------


def dedupe(events: list[Event]) -> list[Event]:
    """Return ``events`` with duplicates collapsed into canonical records.

    Stable for non-duplicates: events that don't match anything keep their relative
    input order.
    """
    if len(events) < 2:
        return list(events)

    # Index each event by its block key. We keep insertion order so the final output
    # remains stable for non-duplicates.
    blocks: dict[tuple[str, str], list[int]] = {}
    for index, event in enumerate(events):
        blocks.setdefault(_block_key(event), []).append(index)

    # union-find over event indices: every index starts as its own group.
    parent = list(range(len(events)))

    def _find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def _union(i: int, j: int) -> None:
        ri, rj = _find(i), _find(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)  # bias toward earlier index for determinism

    for indices in blocks.values():
        if len(indices) < 2:
            continue
        for outer_pos, i in enumerate(indices):
            for j in indices[outer_pos + 1 :]:
                if _is_duplicate(events[i], events[j]):
                    _union(i, j)

    # Group by union-find root, preserving the order of the first occurrence per group.
    groups: dict[int, list[int]] = {}
    group_order: list[int] = []
    for index in range(len(events)):
        root = _find(index)
        if root not in groups:
            groups[root] = []
            group_order.append(root)
        groups[root].append(index)

    merged: list[Event] = []
    for root in group_order:
        members = [events[i] for i in groups[root]]
        merged.append(_merge_group(members))
    return merged


# --- Blocking / pair matching ------------------------------------------------------


def _block_key(event: Event) -> tuple[str, str]:
    """``(lowercased city OR "", UTC calendar day ISO)``.

    Empty city is a legal block of its own — events without a city only collide with
    other no-city events on the same day, never with city-tagged ones.
    """
    city = (event.venue.city or "").strip().lower()
    day = event.starts_at.date().isoformat()  # ``starts_at`` is already aware-UTC.
    return (city, day)


def _is_duplicate(a: Event, b: Event) -> bool:
    """Pair match: fuzzy title AND (same venue name OR close coordinates)."""
    title_ratio = fuzz.token_set_ratio(a.title, b.title)
    if title_ratio < _TITLE_SIMILARITY_THRESHOLD:
        return False
    return _venue_matches(a, b)


def _venue_matches(a: Event, b: Event) -> bool:
    name_a = (a.venue.name or "").strip().lower()
    name_b = (b.venue.name or "").strip().lower()
    if name_a and name_b and name_a == name_b:
        return True

    if (
        a.venue.latitude is not None
        and a.venue.longitude is not None
        and b.venue.latitude is not None
        and b.venue.longitude is not None
    ):
        distance = _haversine_km(
            a.venue.latitude, a.venue.longitude, b.venue.latitude, b.venue.longitude
        )
        if distance <= _VENUE_DISTANCE_KM:
            return True
    return False


# --- Merging -----------------------------------------------------------------------


def _merge_group(members: list[Event]) -> Event:
    """Collapse a duplicate group into the highest-priority canonical record.

    Source priority is decided by the *first* source on each event (the source that
    produced that ingestion record). Sources from every member are merged into the
    canonical event's ``sources[]`` with URL-level deduplication.
    """
    if len(members) == 1:
        return members[0]

    canonical = min(members, key=_priority_rank)

    longest_title = max((e.title for e in members), key=len)
    descriptions = [e.description for e in members if e.description]
    longest_description = max(descriptions, key=len) if descriptions else canonical.description

    merged_sources = _merge_sources(members)

    return canonical.model_copy(
        update={
            "title": longest_title,
            "description": longest_description,
            "sources": merged_sources,
        }
    )


def _priority_rank(event: Event) -> tuple[int, int]:
    """Lower is better. Rank by the priority of the event's *first* source name."""
    first_source = event.sources[0].name.lower() if event.sources else ""
    try:
        primary = _SOURCE_PRIORITY.index(first_source)
    except ValueError:
        primary = len(_SOURCE_PRIORITY)  # unknown sources sort last
    # Secondary tiebreaker: number of sources (more sources -> stronger record).
    return (primary, -len(event.sources))


def _merge_sources(members: Iterable[Event]) -> list[EventSource]:
    """Concatenate sources across the group, deduplicating by URL.

    Order: walk the group in input order, then within each event keep its source order,
    so the canonical event's own sources lead.
    """
    seen: set[str] = set()
    out: list[EventSource] = []
    # Order: canonical's sources first, then everyone else's. We approximate this by
    # walking the priority-sorted list of members.
    sorted_members = sorted(members, key=_priority_rank)
    for event in sorted_members:
        for source in event.sources:
            url = str(source.url)
            if url in seen:
                continue
            seen.add(url)
            out.append(source)
    return out


# --- Geo helper --------------------------------------------------------------------


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))
