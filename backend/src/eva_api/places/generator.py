"""Generate a :class:`PlaceCard` from public signals (the "IG-recreation" pipeline).

Pipeline (mirrors the venue profiler — same compliance guarantees):

1. Gather public, attributable :class:`~eva_api.research.sources.Signal` snippets from
   Google Maps, Reddit (official API only), and the configured web-search provider
   (Tavily when keyed, else :class:`NullWebSearchProvider`).
2. **If no signal could be gathered, return ``None``.** Never fabricate.
3. Ask the centralised LLM (``eva_api.aihub.chat``) to summarise the snippets into a
   single ``vibe`` sentence + up to 4 ``highlights`` bullets. JSON-only output, parsed
   defensively — LLM failure degrades gracefully (the card still ships with vibe="" can
   never happen because we require ``min_length=1`` on vibe, so we keep a safe fallback).
4. Fetch a free image (Wikimedia first, Unsplash optional). ``None`` is fine — the
   frontend renders a category-tinted gradient placeholder.
5. Return a :class:`PlaceCard` whose ``sources`` are the de-duplicated
   :class:`ProfileSource`s of the gathered signals — attribution mandatory.

The output is a *characteristic, never an event* (CLAUDE.md): the model itself has no
date field (enforced by ``PlaceCard.model_fields``) so this pipeline cannot produce a
dated listing even by mistake.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable

from eva_api.models.event import EventCategory
from eva_api.models.place_card import PlaceCard
from eva_api.models.venue import Venue
from eva_api.models.venue_profile import ProfileSource
from eva_api.research.images import fetch_free_image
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

_PROMPT_TEMPLATE = """You summarise a venue from public snippets, for a presentational \
"place card". You describe what the venue IS USUALLY LIKE — a characteristic, NEVER a \
specific dated event. Do not invent dates, times, lineups, or specific events.

Venue: {venue_name} (type: {venue_type}, city: {venue_city})

Public snippets (each from a public source):
{snippets}

Return ONLY a JSON object with these keys:
- "vibe": ONE short sentence describing the place. Required.
- "highlights": list of 1-4 short bullet points (each <= 12 words) drawn from the \
snippets. Do NOT mention specific dates or events.
Output JSON only, no prose.
"""


def _gather_signals(
    venue: Venue,
    settings: Settings,
    web_provider: WebSearchProvider,
) -> list[Signal]:
    """Collect public, attributable signals from every configured source, defensively.

    Notably we do **not** include OSM signals here. ``research.osm.osm_signals`` returns
    snippets describing amenities NEAR the venue (within 80m), not the venue itself —
    feeding them to the LLM as "snippets about this venue" produces summaries
    anchored to neighbouring places with sources pointing at unrelated OSM elements.
    OSM data should be used as a category/genre prior (future work) or as a discovery
    seed (already done in :func:`research.osm.discover_city_venues`), but not as
    presentational signal text. An OSM-discovered venue with no Reddit / Google Maps /
    web-search mention correctly yields no card — CLAUDE.md "never invent".
    """

    signals: list[Signal] = []
    signals.extend(google_maps_signals(venue, settings))
    signals.extend(reddit_mentions(venue, settings))
    signals.extend(
        web_mentions(
            venue,
            f"{venue.name} {venue.city or ''}".strip(),
            provider=web_provider,
        )
    )
    return signals


def _build_prompt(venue: Venue, signals: list[Signal]) -> str:
    snippet_lines = "\n".join(f"- [{s.source.name}] {s.text}" for s in signals)
    return _PROMPT_TEMPLATE.format(
        venue_name=venue.name,
        venue_type=venue.type or "unknown",
        venue_city=venue.city or "unknown",
        snippets=snippet_lines,
    )


def _extract_json(raw: str) -> dict:
    """Best-effort extraction of the JSON object from an LLM response.

    Mirrors :func:`eva_api.research.venue_profiler._extract_json` — kept local so the two
    pipelines stay independently evolvable.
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


def _coerce_highlights(raw: object) -> list[str]:
    """Coerce the LLM ``highlights`` field to ``list[str]`` with max length 4."""

    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        if isinstance(item, str):
            stripped = item.strip()
            if stripped:
                out.append(stripped)
        if len(out) == 4:
            break
    return out


def _dedup_sources(signals: list[Signal]) -> list[ProfileSource]:
    """Return the unique :class:`ProfileSource` per signal, preserving first-seen order."""

    seen: set[str] = set()
    out: list[ProfileSource] = []
    for sig in signals:
        key = str(sig.source.url)
        if key in seen:
            continue
        seen.add(key)
        out.append(sig.source)
    return out


async def generate_place_card(
    venue: Venue,
    *,
    category: EventCategory,
    settings: Settings,
    web_provider: WebSearchProvider | None = None,
    llm_chat: LLMChat | None = None,
) -> PlaceCard | None:
    """Build a :class:`PlaceCard` for ``venue``, or ``None`` when no public signal exists.

    All LLM calls route through :mod:`eva_api.aihub` by default (per CLAUDE.md);
    ``llm_chat`` is injectable so tests can stub the network. ``web_provider`` likewise
    defaults to the configured backend (Tavily when keyed, else null).
    """

    if web_provider is None:
        web_provider = get_web_search_provider(settings)
    if llm_chat is None:
        # Lazy import keeps test paths free of the requests/langchain dependency chain
        # and matches the venue_profiler pattern.
        from eva_api import aihub

        llm_chat = aihub.chat

    signals = _gather_signals(venue, settings, web_provider)
    if not signals:
        logger.info("No public signals gathered for %s; returning None.", venue.name)
        return None

    prompt = _build_prompt(venue, signals)
    vibe: str | None = None
    highlights: list[str] = []
    try:
        raw = llm_chat(prompt)
        parsed = _extract_json(raw)
        raw_vibe = parsed.get("vibe")
        if isinstance(raw_vibe, str) and raw_vibe.strip():
            vibe = raw_vibe.strip()
        highlights = _coerce_highlights(parsed.get("highlights"))
    except Exception as exc:  # noqa: BLE001 — defensive: never crash on LLM failure.
        logger.warning("LLM place-card summary failed for %s: %s", venue.name, exc)

    if vibe is None:
        # Vibe is required (``min_length=1``). When the LLM failed/returned nothing usable,
        # fall back to a minimal, source-anchored sentence that introduces no new facts.
        type_part = f" {venue.type}" if venue.type else ""
        city_part = f" in {venue.city}" if venue.city else ""
        vibe = f"{venue.name} is a public{type_part}{city_part}.".strip()

    # Image lookup: a query mixing venue + city + type/category gives Wikimedia / Unsplash
    # the best shot at a relevant photo. ``None`` is fine — frontend renders a gradient.
    image_query = " ".join(
        part for part in (venue.name, venue.city or "", venue.type or category.value) if part
    ).strip()
    image = fetch_free_image(image_query, settings)
    image_url = image["url"] if image else None
    image_attribution = image["attribution"] if image else None

    return PlaceCard(
        venue_id=venue.id,
        venue=venue,
        category=category,
        vibe=vibe,
        highlights=highlights,
        image_url=image_url,
        image_attribution=image_attribution,
        sources=_dedup_sources(signals),
    )
