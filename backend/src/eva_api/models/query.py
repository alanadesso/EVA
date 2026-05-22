"""Parsed search query — the structured form of a user's free-text request.

The AI **parses** a query into this model (it never invents events); the ranker then uses
it to narrow and order the aggregated index. Keeping it a typed Pydantic model means the
LLM's output crosses the boundary as a validated contract, with a deterministic heuristic
fallback when no LLM is available.
"""

from __future__ import annotations

from pydantic import AwareDatetime, BaseModel, Field

from eva_api.models.event import EventCategory


class EventQuery(BaseModel):
    """A normalized search intent. Every field is optional — an empty query means
    "no filter", which the ranker treats as the smart-suggestions case."""

    categories: list[EventCategory] = Field(default_factory=list)
    date_from: AwareDatetime | None = None
    date_to: AwareDatetime | None = None
    near: str | None = Field(
        default=None, description="Free-text locality hint (e.g. a neighbourhood or venue)."
    )
    radius_km: int | None = Field(default=None, ge=0)
    text: str | None = Field(default=None, description="Residual free-text for semantic match.")
