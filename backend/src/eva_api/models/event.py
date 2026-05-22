"""Canonical event record.

Two CLAUDE.md invariants are enforced *structurally* in this module so they cannot be
violated by accident anywhere downstream:

1. **Never invent an event / source-link everything.** ``Event.sources`` must contain at
   least one ``EventSource`` (each with a real URL). A sourceless event cannot be
   constructed — it raises ``ValidationError``.
2. **Explicit lifecycle states.** ``status`` is a closed enum (scheduled / cancelled /
   sold_out / postponed); times are stored in UTC.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

from eva_api.models.venue import Venue


class EventCategory(StrEnum):
    """The 11 launch categories (CLAUDE.md). Each maps to a signature UI accent, but the
    UI never relies on colour alone — always colour + icon + label."""

    MUSIC = "music"
    THEATRE = "theatre"
    NIGHTLIFE = "nightlife"
    FOOD_WINE = "food_wine"
    SPORTS = "sports"
    ART = "art"
    FAMILY = "family"
    CIVIC = "civic"
    FESTIVALS = "festivals"
    COMMUNITY = "community"
    CONFERENCES = "conferences"


class EventStatus(StrEnum):
    """Lifecycle state. Cancelled / sold-out / postponed are handled explicitly so they
    can be surfaced on the card rather than silently dropped."""

    SCHEDULED = "scheduled"
    CANCELLED = "cancelled"
    SOLD_OUT = "sold_out"
    POSTPONED = "postponed"


class EventSource(BaseModel):
    """Provenance for an event. Every canonical event keeps at least one of these so it
    always links back to where the fact came from, with a freshness timestamp."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, description="Source/adapter name, e.g. 'ticketmaster'.")
    url: HttpUrl = Field(description="Canonical link back to the event on the source.")
    fetched_at: AwareDatetime = Field(
        default_factory=lambda: datetime.now(UTC),
        description="When this source was last read (UTC).",
    )

    @field_validator("fetched_at")
    @classmethod
    def _to_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class Event(BaseModel):
    """The single deduplicated representation of an event, regardless of how many sources
    reported it. This is the contract the frontend consumes and that every source adapter
    must validate into."""

    model_config = ConfigDict(use_enum_values=False)

    id: UUID = Field(default_factory=uuid4)
    title: str = Field(min_length=1)
    description: str | None = None
    category: EventCategory

    # All times UTC. ``ends_at`` optional; lifecycle/expiry resolves against venue tz.
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None = None

    venue: Venue
    status: EventStatus = EventStatus.SCHEDULED

    image_url: HttpUrl | None = None
    # Presentational AI flyers must be labelled and never introduce facts (CLAUDE.md).
    image_is_ai_generated: bool = False

    # >= 1 enforced below. This is the "never invent an event" guardrail.
    sources: list[EventSource] = Field(min_length=1)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def _to_utc(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value is not None else None

    @model_validator(mode="after")
    def _check_time_order(self) -> Event:
        if self.ends_at is not None and self.ends_at < self.starts_at:
            raise ValueError("ends_at must not be before starts_at")
        return self

    @property
    def is_active(self) -> bool:
        """True if the event is future/ongoing — the rule for the served active index.

        Resolves "past" against UTC now; for events with no end time, treats the event
        as ongoing through its start (callers may apply an end-of-day buffer per venue tz).
        """
        now = datetime.now(UTC)
        reference = self.ends_at or self.starts_at
        return reference >= now
