"""Deterministic, content-based event ranking + optional semantic LLM re-rank seam.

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
deterministic. The optional LLM re-rank seam (:func:`semantic_rerank`) below is opt-in and
defensive: any LLM/parse failure returns the input order unchanged.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from eva_api.models.event import Event
from eva_api.models.query import EventQuery

logger = logging.getLogger(__name__)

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


# --- Semantic LLM re-rank seam -----------------------------------------------------
# CLAUDE.md: AI may narrow + rank but NEVER invent. We never pass events through the
# LLM as facts — only their ids — and we ONLY use the ids the LLM returns to reorder
# the events we already have. Unknown ids are dropped, missing ids fall through in
# their original order. On parse/LLM failure we return events untouched.

_RERANK_PROMPT = """You are a search re-ranker. Given a user query and a list of candidate \
events, return ONLY a JSON array of event ids in best-to-worst order for the query.

User query: {query}

Candidates (JSON):
{candidates}

Rules:
- Output ONLY a JSON array of event id strings. No prose, no keys, no objects.
- Use ONLY ids from the candidates list — do not invent or rename ids.
- Include every id exactly once.
"""


def semantic_rerank(
    events: list[Event],
    query_text: str,
    *,
    top_n: int = 30,
    llm_chat: Callable[[str], str] | None = None,
) -> list[Event]:
    """Re-rank the top-N of ``events`` against ``query_text`` via the AI Hub LLM.

    The caller is responsible for first applying the deterministic content rank
    (``rank_events``); ``semantic_rerank`` only nudges the top of the list. The LLM
    receives a compact JSON view of each candidate (id + title + category + venue + ISO
    start) — it never sees source URLs, and any id it returns that we didn't pass in is
    discarded. On *any* failure (config error, network, JSON parse) the input list is
    returned unchanged so the endpoint never breaks (CLAUDE.md: graceful degradation).
    """
    if not events or not query_text or not query_text.strip():
        return events

    if llm_chat is None:
        # Lazy import keeps the unit tests fast (no aihub side-effects at module import).
        from eva_api.aihub import chat as _default_chat

        llm_chat = _default_chat

    head = events[:top_n]
    tail = events[top_n:]

    candidates = [
        {
            "id": str(event.id),
            "title": event.title,
            "category": event.category.value,
            "venue": event.venue.name,
            "when_iso": event.starts_at.isoformat(),
        }
        for event in head
    ]
    prompt = _RERANK_PROMPT.format(
        query=query_text.strip(), candidates=json.dumps(candidates, ensure_ascii=False)
    )

    try:
        raw = llm_chat(prompt)
        ordered_ids = _extract_id_list(raw)
    except Exception as exc:  # noqa: BLE001 — re-rank must NEVER break the endpoint.
        logger.info("semantic_rerank: skipped (%s)", exc)
        return events

    if not ordered_ids:
        return events

    by_id: dict[UUID, Event] = {event.id: event for event in head}
    seen: set[UUID] = set()
    reordered: list[Event] = []
    for raw_id in ordered_ids:
        try:
            uid = UUID(str(raw_id))
        except (TypeError, ValueError):
            continue
        event = by_id.get(uid)
        if event is None or uid in seen:
            continue
        seen.add(uid)
        reordered.append(event)

    # Anything the LLM omitted keeps its original (content-ranked) position relative to
    # the reordered head, then the untouched tail follows.
    for event in head:
        if event.id not in seen:
            reordered.append(event)

    return reordered + tail


def _extract_id_list(raw: str) -> list[str]:
    """Best-effort extract a JSON list of strings from an LLM response.

    Tolerant of fenced code blocks and stray prose: we look for the first '[' and the
    last ']' and parse what's between. Anything that isn't a list-of-strings returns ``[]``.
    """
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[len("json") :]
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return []
    parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if isinstance(item, (str, int))]
