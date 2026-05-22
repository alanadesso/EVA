"""Venue profile — a summary of what a venue *usually does*.

Built from public third-party sources (Google Maps category/reviews, Reddit, press/blog
mentions). Two uses (CLAUDE.md): (1) "check this place" suggestions, (2) priors for
parsing/ranking.

HARD LINE, enforced structurally: a profile is a *characteristic, never an event*. This
model deliberately has **no date/time field**, so it cannot be coerced into a dated
listing — preserving the never-invent-an-event principle. ``ProfileSource`` keeps
attribution for everything the profile claims (public data only, no scraping of feeds).
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl

from eva_api.models.event import EventCategory


class ProfileSource(BaseModel):
    """Where a piece of the profile came from (e.g. a Google Maps listing, a Reddit
    thread, a press article). Attribution is mandatory."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, description="e.g. 'google_maps', 'reddit', 'press'.")
    url: HttpUrl
    fetched_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))


class VenueProfile(BaseModel):
    """Characteristic summary of a venue. NOT an event and cannot become one."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    venue_id: UUID = Field(description="FK to the Venue this profile describes.")

    # What the venue is usually about.
    genres: list[str] = Field(default_factory=list)
    typical_categories: list[EventCategory] = Field(default_factory=list)
    busy_days: list[str] = Field(default_factory=list, description="e.g. ['friday', 'saturday'].")
    vibe: str | None = Field(
        default=None, description="Short free-text characterisation; AI-summarised."
    )

    # Confidence in [0, 1] from the summarisation step; low confidence → review/ignore.
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    summarized_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))

    # >= 1 source so every profile is attributable to public data.
    sources: list[ProfileSource] = Field(min_length=1)
