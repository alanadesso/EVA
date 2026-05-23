"""AI-generated venue place card — characteristic, NEVER an event.

A :class:`PlaceCard` is the "IG recreation" surface: a presentational summary of *what a
venue is usually like*, built from public mentions (Reddit, Google Maps, web search) and
paired with a free image (Wikimedia Commons, optional Unsplash fallback).

HARD LINE (CLAUDE.md), enforced structurally in this module:

1. **Profile, not an event.** This model has **no** ``starts_at`` / ``ends_at`` / ``date``
   field. A place card describes a characteristic; it cannot be coerced into a dated
   listing. The companion test asserts ``"starts_at" not in PlaceCard.model_fields`` so
   no future refactor can smuggle the field back in.
2. **Attribution mandatory.** ``sources`` must contain at least one
   :class:`~eva_api.models.venue_profile.ProfileSource` — every claim is attributable to
   public data.
3. **AI-generated, always labelled.** ``ai_generated`` is a closed ``Literal[True]`` so it
   cannot be turned off downstream; the frontend must badge the card accordingly.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl

from eva_api.models.event import EventCategory
from eva_api.models.venue import Venue
from eva_api.models.venue_profile import ProfileSource


class PlaceCard(BaseModel):
    """AI-summarised characteristic of a venue, presented as a card.

    Fields are deliberately presentational: a single ``vibe`` sentence, a handful of
    ``highlights`` bullets, an optional free image, and the real public sources behind
    every claim. **No date/time field by design** — this is a profile, not an event.
    """

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    venue_id: UUID = Field(description="FK to the Venue this card describes.")
    venue: Venue = Field(description="The venue itself (denormalised for serving).")
    category: EventCategory = Field(
        description=(
            "The category the card visually maps to (drives accent colour + icon). Picked "
            "by the caller from the venue's typical categories — never invented per-card."
        )
    )

    # AI-summarised free text, anchored to the gathered public snippets — never invented.
    vibe: str = Field(min_length=1, description="One short AI-summarised sentence.")
    highlights: list[str] = Field(
        default_factory=list,
        max_length=4,
        description="1-4 short bullet items drawn from public mentions (AI-summarised).",
    )

    # Free image (Wikimedia Commons; optional Unsplash fallback). May be None.
    image_url: HttpUrl | None = None
    image_attribution: str | None = Field(
        default=None,
        description=(
            "Human-readable attribution string for the image (author + licence + source "
            "URL). Required wherever ``image_url`` is set; the generator only emits the "
            "pair together."
        ),
    )

    # >= 1 enforced. Attribution is mandatory — every card links back to public data.
    sources: list[ProfileSource] = Field(min_length=1)

    generated_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))

    # Closed literal so this can never be silently flipped off. The frontend MUST render
    # an "AI-generated" badge whenever this surface is shown.
    ai_generated: Literal[True] = True
