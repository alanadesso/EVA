"""Venue registry model.

The venue registry is the foundational asset (CLAUDE.md): an event tied to a venue
*inherits the venue's coordinates*, so we never parse a location out of free text, and
the geocoded Google Places ``place_id`` is the canonical venue key used for dedup.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Venue(BaseModel):
    """A physical place where events happen.

    ``place_id`` is optional because long-tail / cold-start venues may be recorded
    before they are geocoded, but coordinates should be populated as soon as known so
    events can inherit location.
    """

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    name: str = Field(min_length=1)
    # Free-form type (bar, club, concert hall, theatre, lounge, ...). Kept loose on
    # purpose — the curated taxonomy lives in the venue profile, not here.
    type: str | None = None

    # Canonical venue key for deduplication (Google Places). Optional pre-geocoding.
    place_id: str | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)

    # IANA timezone used to resolve "is this event past?" (Lugano = Europe/Zurich).
    timezone: str = "Europe/Zurich"
    city: str | None = None

    website: HttpUrl | None = None
    instagram: str | None = None  # handle, not URL
    facebook: str | None = None  # page slug/handle, not URL
