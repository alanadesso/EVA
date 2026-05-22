"""Response schema for the shortlist endpoint."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from eva_api.models import Event


class ShortlistResponse(BaseModel):
    """The AI-narrowed (for now: aggregated + active-filtered) set of real events.

    ``source`` tells the client whether these came from a live aggregation pass
    (``"live"``) or the cold-start seed fallback (``"seed"``).
    """

    events: list[Event]
    count: int = Field(ge=0)
    source: Literal["live", "seed"]
