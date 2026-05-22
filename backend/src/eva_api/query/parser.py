"""Parse free-text search input into a validated :class:`EventQuery`.

Flow (CLAUDE.md: the AI parses/narrows, never invents events; cheap models, route every
LLM call through the ``eva_api.aihub`` layer):

1. Ask the AI Hub to emit a small JSON object describing the user's intent.
2. Coerce that JSON into the typed ``EventQuery`` contract — mapping category strings to
   the closed ``EventCategory`` enum (dropping unknowns) and resolving relative date words
   ("today", "tonight", "this weekend", "next week") to aware-UTC ``date_from``/``date_to``.
3. On *any* failure (no API key -> ``AIHubConfigError``, network error, malformed JSON),
   fall back to a deterministic keyword heuristic over the raw text.

``parse_query`` never raises and always returns an ``EventQuery``; blank input yields an
empty query (the smart-suggestions case).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, time, timedelta

from eva_api import aihub
from eva_api.aihub import AIHubConfigError
from eva_api.models.event import EventCategory
from eva_api.models.query import EventQuery
from eva_api.settings import Settings

logger = logging.getLogger(__name__)

# Keyword -> category map for the deterministic fallback. Keys are matched as whole-ish
# substrings against the lowercased input; the canonical category name is always included.
_CATEGORY_KEYWORDS: dict[EventCategory, tuple[str, ...]] = {
    EventCategory.MUSIC: ("music", "concert", "gig", "live band", "jazz", "dj set"),
    EventCategory.THEATRE: ("theatre", "theater", "play", "drama", "opera"),
    EventCategory.NIGHTLIFE: ("nightlife", "club", "party", "clubbing", "rave"),
    EventCategory.FOOD_WINE: ("food", "wine", "tasting", "dinner", "culinary", "food_wine"),
    EventCategory.SPORTS: ("sport", "sports", "match", "game", "race", "tournament"),
    EventCategory.ART: ("art", "exhibition", "gallery", "museum", "vernissage"),
    EventCategory.FAMILY: ("family", "kids", "children", "child-friendly"),
    EventCategory.CIVIC: ("civic", "council", "town hall", "public meeting"),
    EventCategory.FESTIVALS: ("festival", "festivals", "fest"),
    EventCategory.COMMUNITY: ("community", "meetup", "gathering", "volunteer"),
    EventCategory.CONFERENCES: ("conference", "conferences", "summit", "talk", "workshop"),
}

_VALID_CATEGORY_VALUES = {c.value for c in EventCategory}

_PROMPT_TEMPLATE = """You parse a user's free-text event search into a JSON object. \
You do NOT invent events — you only extract the user's intent.

User query: {text}

Today's date (UTC) is {today}. Resolve any relative dates against it.

Return ONLY a JSON object with these keys (use null / [] when not mentioned):
- "categories": list using ONLY these allowed values: {allowed_categories}.
- "date_from": ISO-8601 datetime with timezone (UTC), or null.
- "date_to": ISO-8601 datetime with timezone (UTC), or null.
- "near": a short locality/venue hint string, or null.
- "radius_km": an integer number of kilometres, or null.
- "text": any residual free-text useful for semantic match, or null.
Output JSON only, no prose.
"""


def parse_query(text: str, settings: Settings) -> EventQuery:
    """Parse ``text`` into an :class:`EventQuery`. Never raises.

    Uses the AI Hub when configured; otherwise (or on any error) falls back to a
    deterministic keyword/date heuristic. Blank input returns an empty query.
    """

    if text is None or not text.strip():
        return EventQuery()

    try:
        raw = aihub.chat(_build_prompt(text), settings)
        parsed = _extract_json(raw)
        return _coerce_query(parsed, text)
    except (AIHubConfigError, Exception) as exc:  # noqa: BLE001 — must never raise.
        logger.info("parse_query: falling back to heuristic (%s)", exc)
        return _heuristic_query(text)


def _build_prompt(text: str) -> str:
    allowed = ", ".join(c.value for c in EventCategory)
    return _PROMPT_TEMPLATE.format(
        text=text.strip(),
        today=datetime.now(UTC).date().isoformat(),
        allowed_categories=allowed,
    )


def _extract_json(raw: str) -> dict:
    """Best-effort extraction of a JSON object from an LLM response (fenced-block tolerant).

    Local helper mirroring the approach in ``research.venue_profiler`` (per task guidance
    we replicate rather than import its private helper).
    """

    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[len("json") :]
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in LLM response.")
    return json.loads(text[start : end + 1])


# --------------------------------------------------------------------------------------
# Coercion of LLM JSON -> EventQuery
# --------------------------------------------------------------------------------------
def _coerce_query(parsed: dict, original_text: str) -> EventQuery:
    categories = _coerce_categories(parsed.get("categories"))
    date_from = _coerce_dt(parsed.get("date_from"))
    date_to = _coerce_dt(parsed.get("date_to"))

    # If the model gave no usable dates, still honour obvious relative-date words so the
    # caller gets a date window even from a terse LLM.
    if date_from is None and date_to is None:
        date_from, date_to = _relative_dates(original_text)

    near = parsed.get("near") if isinstance(parsed.get("near"), str) else None
    radius_km = _coerce_radius(parsed.get("radius_km"))
    residual = parsed.get("text") if isinstance(parsed.get("text"), str) else None

    return EventQuery(
        categories=categories,
        date_from=date_from,
        date_to=date_to,
        near=(near.strip() or None) if near else None,
        radius_km=radius_km,
        text=(residual.strip() or None) if residual else None,
    )


def _coerce_categories(raw: object) -> list[EventCategory]:
    if not isinstance(raw, list):
        return []
    out: list[EventCategory] = []
    for item in raw:
        if isinstance(item, str) and item.lower() in _VALID_CATEGORY_VALUES:
            value = EventCategory(item.lower())
            if value not in out:
                out.append(value)
    return out


def _coerce_dt(raw: object) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    candidate = raw.strip()
    # ``fromisoformat`` accepts "Z" suffix only from Python 3.11+, which we target.
    try:
        parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _coerce_radius(raw: object) -> int | None:
    if isinstance(raw, bool):  # bool is an int subclass — reject explicitly.
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    if isinstance(raw, float):
        return int(raw) if raw >= 0 else None
    if isinstance(raw, str) and raw.strip().isdigit():
        return int(raw.strip())
    return None


# --------------------------------------------------------------------------------------
# Deterministic heuristic fallback (no LLM)
# --------------------------------------------------------------------------------------
def _heuristic_query(text: str) -> EventQuery:
    lowered = text.lower()

    categories: list[EventCategory] = []
    for category, keywords in _CATEGORY_KEYWORDS.items():
        if category.value in lowered or any(kw in lowered for kw in keywords):
            categories.append(category)

    date_from, date_to = _relative_dates(text)

    return EventQuery(
        categories=categories,
        date_from=date_from,
        date_to=date_to,
        # Keep the raw text for downstream semantic match — we extracted no structured
        # locality here, so the residual is the whole query.
        text=text.strip() or None,
    )


def _relative_dates(text: str) -> tuple[datetime | None, datetime | None]:
    """Resolve common relative-date words to an aware-UTC [from, to] window.

    Windows are computed against UTC ``now``. "this weekend" = upcoming Sat 00:00 -> Sun
    23:59:59; "next week" = next Monday -> following Sunday. Returns ``(None, None)`` when
    no recognised keyword is present.
    """

    lowered = text.lower()
    now = datetime.now(UTC)
    today_start = datetime.combine(now.date(), time.min, tzinfo=UTC)
    today_end = datetime.combine(now.date(), time.max, tzinfo=UTC)

    if "tonight" in lowered:
        # Tonight: from now through end of today.
        return now, today_end
    if "today" in lowered:
        return today_start, today_end
    if "tomorrow" in lowered:
        tomorrow = today_start + timedelta(days=1)
        return tomorrow, tomorrow + timedelta(hours=23, minutes=59, seconds=59)
    if "this weekend" in lowered or "weekend" in lowered:
        # Upcoming Saturday (today if it's already Sat/Sun) through Sunday end.
        weekday = now.weekday()  # Mon=0 .. Sun=6
        days_to_sat = (5 - weekday) % 7
        # If it's already the weekend, anchor on the current day.
        sat = today_start if weekday >= 5 else today_start + timedelta(days=days_to_sat)
        sun_end = sat + timedelta(days=1, hours=23, minutes=59, seconds=59)
        return sat, sun_end
    if "next week" in lowered:
        weekday = now.weekday()
        days_to_next_mon = (7 - weekday) % 7 or 7
        mon = today_start + timedelta(days=days_to_next_mon)
        sun_end = mon + timedelta(days=6, hours=23, minutes=59, seconds=59)
        return mon, sun_end
    if "this week" in lowered:
        sun_end = today_start + timedelta(
            days=(6 - now.weekday()), hours=23, minutes=59, seconds=59
        )
        return now, sun_end

    return None, None
