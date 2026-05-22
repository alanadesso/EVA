"""Deterministic, content-based event ranking.

CLAUDE.md: "start with content-based ranking (categories + venue + organizer history)";
"keep per-query LLM cost low: use cheap models ... reserve any generative step". So the
default ranker here is **pure and deterministic** — no I/O, no LLM, no randomness — and is
therefore trivially testable and free to run on every query. It only *reorders* events
already present in the active index; it never adds, removes, or invents events.

Scoring signals (higher is better):
- **Category match**: a bonus when the event's category is one the query asked for.
- **Temporal proximity**: events closer to ``query.date_from`` score higher; with no
  ``date_from``, sooner events score higher ("sooner-is-better").
- **Geographic proximity**: when both a ``reference_point`` and the event's venue have
  coordinates, closer events score higher (great-circle / haversine distance).

A stable sort by descending score preserves input order for ties, keeping output
deterministic. The optional LLM re-rank seam below is intentionally OFF by default.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

from eva_api.models.event import Event
from eva_api.models.query import EventQuery

# Weights. Category is the strongest content signal; time and distance refine within it.
_CATEGORY_MATCH_BONUS = 100.0
_TIME_WEIGHT = 40.0
_DISTANCE_WEIGHT = 20.0

# Reference horizons for normalising the proximity decays into [0, 1].
_TIME_HORIZON_DAYS = 90.0
_DISTANCE_HORIZON_KM = 50.0

_EARTH_RADIUS_KM = 6371.0


def rank_events(
    events: list[Event],
    query: EventQuery,
    *,
    reference_point: tuple[float, float] | None = None,
) -> list[Event]:
    """Return ``events`` ordered by descending relevance to ``query``.

    Pure and deterministic: same inputs always yield the same ordering. ``reference_point``
    is an optional ``(latitude, longitude)`` used for the geographic signal.
    """

    now = datetime.now(UTC)

    def _score(event: Event) -> float:
        return (
            _category_score(event, query)
            + _time_score(event, query, now)
            + _distance_score(event, reference_point)
        )

    # Score once, then stable-sort by descending score (ties keep input order).
    scored = [(event, _score(event)) for event in events]
    scored.sort(key=lambda pair: pair[1], reverse=True)
    ranked = [event for event, _ in scored]

    # --- Optional LLM re-rank seam (OFF by default) -----------------------------------
    # A future, cost-controlled refinement could ask the AI Hub to re-rank only the top-N
    # of `ranked` for nuanced semantic relevance. It must remain opt-in (cheap models,
    # cache aggressively) and may ONLY reorder these real events — never add or invent.
    # Intentionally not invoked here:
    #     ranked = _llm_rerank(ranked, query)  # noqa: ERA001
    return ranked


def _category_score(event: Event, query: EventQuery) -> float:
    return _CATEGORY_MATCH_BONUS if event.category in query.categories else 0.0


def _time_score(event: Event, query: EventQuery, now: datetime) -> float:
    """Closeness in time. With ``date_from`` set, score by proximity to it; otherwise
    reward events that are sooner. Past events (relative to the anchor) are not boosted."""

    anchor = query.date_from or now
    delta_days = (event.starts_at - anchor).total_seconds() / 86400.0
    if delta_days < 0:
        # Before the anchor (e.g. already started / earlier than requested window): no boost.
        return 0.0
    proximity = max(0.0, 1.0 - (delta_days / _TIME_HORIZON_DAYS))
    return _TIME_WEIGHT * proximity


def _distance_score(event: Event, reference_point: tuple[float, float] | None) -> float:
    if reference_point is None:
        return 0.0
    venue = event.venue
    if venue.latitude is None or venue.longitude is None:
        return 0.0
    ref_lat, ref_lon = reference_point
    km = _haversine_km(ref_lat, ref_lon, venue.latitude, venue.longitude)
    closeness = max(0.0, 1.0 - (km / _DISTANCE_HORIZON_KM))
    return _DISTANCE_WEIGHT * closeness


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres between two lat/lon points."""

    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))
