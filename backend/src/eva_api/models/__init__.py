"""Canonical Pydantic models — the boundary of truth for the whole system.

Per CLAUDE.md: every event is the single deduplicated representation, must carry at
least one source link, and a venue profile is a *characteristic, never an event*.
These invariants are enforced structurally here, not just by convention.
"""

from eva_api.models.event import (
    Event,
    EventCategory,
    EventSource,
    EventStatus,
)
from eva_api.models.venue import Venue
from eva_api.models.venue_profile import VenueProfile

__all__ = [
    "Event",
    "EventCategory",
    "EventSource",
    "EventStatus",
    "Venue",
    "VenueProfile",
]
