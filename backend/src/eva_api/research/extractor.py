"""Research/extraction agent for long-tail venue program pages.

CLAUDE.md ("Research/extraction agent"): for venues with a public program page but no
API/scraper, an AI agent fetches the page, extracts events, and validates them into the
canonical :class:`Event` model. It **extracts, never fabricates**: every extracted event
keeps its source URL, the raw fetched snapshot is stored alongside the candidate so a
reviewer can verify/re-parse, and low-confidence extractions (confidence < 0.6) are routed
to the moderation queue. All LLM work routes through the ``eva_api.aihub`` layer.

If the page yields no parseable events, this returns ``[]`` — it NEVER fabricates one.
Network and LLM failures are caught and also yield ``[]`` (defensive by design).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

import httpx
from pydantic import BaseModel, Field, HttpUrl, TypeAdapter, ValidationError

from eva_api import aihub
from eva_api.models.event import Event, EventCategory, EventSource
from eva_api.models.venue import Venue
from eva_api.research import moderation
from eva_api.settings import Settings

logger = logging.getLogger(__name__)

# Bound how much page text we send to the LLM (cost control, CLAUDE.md) and how much HTML
# we retain as the verifiable snapshot.
_MAX_PAGE_CHARS = 12_000
_MAX_SNAPSHOT_CHARS = 4_000
_HTTP_TIMEOUT_SECONDS = 20.0
_USER_AGENT = "EVA-ResearchAgent/0.1 (+https://eva.example/about; event aggregation)"

_REVIEW_THRESHOLD = 0.6

_VALID_CATEGORY_VALUES = {c.value for c in EventCategory}
_HTTP_URL = TypeAdapter(HttpUrl)

_PROMPT_TEMPLATE = """You extract real events from the text of a venue's program page. \
EXTRACT, NEVER FABRICATE: only output events that are explicitly present in the page text. \
If the page lists no concrete dated events, return an empty list. Do NOT invent titles, \
dates, venues, or any other fact.

Page URL: {url}
Today's date (UTC) is {today}.

Page text (may be truncated):
\"\"\"
{page_text}
\"\"\"

Return ONLY a JSON object with a single key "events" whose value is a list. Each event is \
an object with these keys:
- "title": the event title (string).
- "category": one of these allowed values: {allowed_categories}.
- "starts_at": ISO-8601 datetime with timezone (UTC), or null if truly unknown.
- "ends_at": ISO-8601 datetime with timezone (UTC), or null.
- "venue_name": the venue name as stated on the page, or null.
- "confidence": a number between 0 and 1 — how certain you are this is a real event \
explicitly stated on the page.
Output JSON only, no prose. Use an empty list when in doubt.
"""


class CandidateEvent(BaseModel):
    """An extracted event awaiting validation/moderation before it joins the index.

    Always carries the verifiable provenance: the canonical ``event`` (source-linked), the
    extraction ``confidence``, the ``raw_snapshot`` of the fetched page, and a
    ``needs_review`` flag (true when confidence is below the review threshold).
    """

    event: Event
    confidence: float = Field(ge=0.0, le=1.0)
    raw_snapshot: str
    needs_review: bool


async def extract_events_from_page(url: str, settings: Settings) -> list[CandidateEvent]:
    """Fetch ``url``, extract candidate events via the AI Hub, and return them.

    Returns ``[]`` on any network/LLM/parse failure or when the page has no parseable
    events (never fabricates). Candidates below the confidence threshold are flagged
    ``needs_review`` and enqueued into the moderation queue.
    """

    html = await _fetch_page(url)
    if html is None:
        return []

    snapshot = html[:_MAX_SNAPSHOT_CHARS]
    page_text = html[:_MAX_PAGE_CHARS]

    try:
        raw = aihub.chat(_build_prompt(url, page_text), settings)
        parsed = _extract_json(raw)
    except Exception as exc:  # noqa: BLE001 — defensive: never propagate LLM errors.
        logger.warning("extractor: LLM extraction failed for %s: %s", url, exc)
        return []

    raw_events = parsed.get("events")
    if not isinstance(raw_events, list):
        return []

    candidates: list[CandidateEvent] = []
    for raw_event in raw_events:
        candidate = _build_candidate(raw_event, url=url, snapshot=snapshot)
        if candidate is None:
            continue
        if candidate.needs_review:
            moderation.enqueue(candidate)
        candidates.append(candidate)

    return candidates


async def _fetch_page(url: str) -> str | None:
    """GET the page text. Returns ``None`` on any HTTP/network error."""
    try:
        async with httpx.AsyncClient(
            timeout=_HTTP_TIMEOUT_SECONDS,
            headers={"User-Agent": _USER_AGENT},
            follow_redirects=True,
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
            return response.text
    except Exception as exc:  # noqa: BLE001 — defensive: degrade to no candidates.
        logger.warning("extractor: failed to fetch %s: %s", url, exc)
        return None


def _build_prompt(url: str, page_text: str) -> str:
    allowed = ", ".join(c.value for c in EventCategory)
    return _PROMPT_TEMPLATE.format(
        url=url,
        today=datetime.now(UTC).date().isoformat(),
        page_text=page_text,
        allowed_categories=allowed,
    )


def _extract_json(raw: str) -> dict:
    """Best-effort JSON-object extraction (fenced-block tolerant).

    Local helper mirroring ``research.venue_profiler`` rather than importing its private
    one (per task guidance).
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


def _build_candidate(
    raw_event: object, *, url: str, snapshot: str
) -> CandidateEvent | None:
    """Validate one raw extracted event into a :class:`CandidateEvent`, or ``None``.

    A missing title or unparseable start time means we cannot stand behind the fact, so we
    skip it rather than guess (never fabricate).
    """

    if not isinstance(raw_event, dict):
        return None

    title = raw_event.get("title")
    if not isinstance(title, str) or not title.strip():
        return None

    starts_at = _coerce_dt(raw_event.get("starts_at"))
    if starts_at is None:
        # No trustworthy date -> not a usable canonical event. Skip rather than invent.
        return None
    ends_at = _coerce_dt(raw_event.get("ends_at"))

    category = _coerce_category(raw_event.get("category"))
    confidence = _coerce_confidence(raw_event.get("confidence"))

    venue_name = raw_event.get("venue_name")
    venue = Venue(name=venue_name.strip() if isinstance(venue_name, str) and venue_name.strip()
                  else "Unknown venue")

    try:
        source_url = _HTTP_URL.validate_python(url)
        event = Event(
            title=title.strip(),
            category=category,
            starts_at=starts_at,
            ends_at=ends_at,
            venue=venue,
            # Source-link everything: the candidate links back to the page it came from.
            sources=[EventSource(name="research", url=source_url)],
        )
    except ValidationError as exc:
        logger.info("extractor: dropping unvalidatable extracted event %r: %s", title, exc)
        return None

    return CandidateEvent(
        event=event,
        confidence=confidence,
        raw_snapshot=snapshot,
        needs_review=confidence < _REVIEW_THRESHOLD,
    )


def _coerce_category(raw: object) -> EventCategory:
    if isinstance(raw, str) and raw.lower() in _VALID_CATEGORY_VALUES:
        return EventCategory(raw.lower())
    # Unknown / missing category -> a neutral default; reviewers can re-categorise.
    return EventCategory.COMMUNITY


def _coerce_dt(raw: object) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _coerce_confidence(raw: object) -> float:
    if isinstance(raw, bool):
        return 0.0
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        # No usable confidence -> heuristic: assume it needs review.
        return 0.0
    return min(1.0, max(0.0, value))
