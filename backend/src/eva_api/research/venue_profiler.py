"""Venue profiler — turn public signals into a :class:`VenueProfile`.

Gathers public, attributable snippets (Google Maps, official Reddit API, pluggable web
mentions), then asks the LLM (via the centralized ``eva_api.aihub`` layer) to summarise
*what the venue usually does*: genres, typical event categories, busy days, vibe.

HARD LINE (CLAUDE.md): the output is a **characteristic, never an event**. ``VenueProfile``
has no date/time field and must never be converted into a dated listing — that would
violate the never-invent-an-event principle. When no public signal can be gathered, this
returns ``None`` rather than fabricating a profile, and every profile is attributed to the
``ProfileSource``s of the signals it was built from.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable

from eva_api import aihub
from eva_api.models.event import EventCategory
from eva_api.models.venue import Venue
from eva_api.models.venue_profile import ProfileSource, VenueProfile
from eva_api.research.providers import get_web_search_provider
from eva_api.research.sources import (
    Signal,
    WebSearchProvider,
    google_maps_signals,
    reddit_mentions,
    web_mentions,
)
from eva_api.settings import Settings

logger = logging.getLogger(__name__)

# Thin, injectable LLM hook so the network call is trivially mockable in tests.
LLMChat = Callable[[str], str]

_PROMPT_TEMPLATE = """You characterise a venue from public snippets. \
You describe what the venue USUALLY does — a characteristic, NEVER a specific dated event. \
Do not invent dates, times, or specific events.

Venue: {venue_name} (type: {venue_type}, city: {venue_city})

Public snippets (each from a public source):
{snippets}

Return ONLY a JSON object with these keys:
- "genres": list of short genre strings (e.g. ["jazz", "electronic"]).
- "typical_categories": list using only these allowed values: {allowed_categories}.
- "busy_days": list of weekday names in lowercase (e.g. ["friday", "saturday"]).
- "vibe": one short sentence, or null.
- "confidence": a number between 0 and 1 reflecting how well the snippets support this.
Output JSON only, no prose.
"""


def _gather_signals(
    venue: Venue,
    settings: Settings,
    web_provider: WebSearchProvider | None,
) -> list[Signal]:
    """Collect signals from every configured public source, defensively."""

    signals: list[Signal] = []
    signals.extend(google_maps_signals(venue, settings))
    signals.extend(reddit_mentions(venue, settings))
    signals.extend(
        web_mentions(venue, f"{venue.name} {venue.city or ''} venue".strip(), provider=web_provider)
    )
    return signals


def _build_prompt(venue: Venue, signals: list[Signal]) -> str:
    snippet_lines = "\n".join(f"- [{s.source.name}] {s.text}" for s in signals)
    allowed = ", ".join(c.value for c in EventCategory)
    return _PROMPT_TEMPLATE.format(
        venue_name=venue.name,
        venue_type=venue.type or "unknown",
        venue_city=venue.city or "unknown",
        snippets=snippet_lines,
        allowed_categories=allowed,
    )


def _extract_json(raw: str) -> dict:
    """Best-effort extraction of the JSON object from an LLM response."""

    text = raw.strip()
    # Tolerate fenced code blocks.
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[len("json") :]
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in LLM response.")
    return json.loads(text[start : end + 1])


def _coerce_categories(raw_categories: object) -> list[EventCategory]:
    """Map raw strings to valid EventCategory values, dropping anything unrecognised."""

    if not isinstance(raw_categories, list):
        return []
    valid = {c.value for c in EventCategory}
    out: list[EventCategory] = []
    for item in raw_categories:
        if isinstance(item, str) and item.lower() in valid:
            out.append(EventCategory(item.lower()))
    return out


def _coerce_str_list(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(item).lower() for item in raw if isinstance(item, str) and item.strip()]


def _coerce_confidence(raw: object) -> float:
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    return min(1.0, max(0.0, value))


async def profile_venue(
    venue: Venue,
    settings: Settings,
    *,
    web_provider: WebSearchProvider | None = None,
    llm_chat: LLMChat = aihub.chat,
) -> VenueProfile | None:
    """Build a :class:`VenueProfile` for ``venue`` from public signals, or ``None``.

    Returns ``None`` when no public signal is gathered (never fabricate a profile). The
    LLM call routes through ``eva_api.aihub`` by default; ``llm_chat`` is injectable so
    the network call is mockable in tests.
    """

    # Default to the configured search backend (Tavily when keyed, else null), while an
    # explicitly-injected provider always wins — keeps the seam fully injectable for tests.
    if web_provider is None:
        web_provider = get_web_search_provider(settings)

    signals = _gather_signals(venue, settings, web_provider)
    if not signals:
        logger.info("No public signals gathered for %s; returning None.", venue.name)
        return None

    prompt = _build_prompt(venue, signals)
    try:
        raw = llm_chat(prompt)
        parsed = _extract_json(raw)
    except Exception as exc:
        logger.warning("LLM profiling failed for %s: %s", venue.name, exc)
        parsed = {}

    # Sources always come from the real gathered signals — attribution is mandatory.
    sources: list[ProfileSource] = [s.source for s in signals]

    return VenueProfile(
        venue_id=venue.id,
        genres=_coerce_str_list(parsed.get("genres")),
        typical_categories=_coerce_categories(parsed.get("typical_categories")),
        busy_days=_coerce_str_list(parsed.get("busy_days")),
        vibe=(parsed.get("vibe") if isinstance(parsed.get("vibe"), str) else None),
        confidence=_coerce_confidence(parsed.get("confidence")),
        sources=sources,
    )
