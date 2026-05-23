"""Response schema for the shortlist endpoint."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from eva_api.models import Event


class ShortlistResponse(BaseModel):
    """The AI-narrowed (for now: aggregated + active-filtered) set of real events.

    ``source`` tells the client where these came from: the persisted store
    (``"store"`` — events ingested into Supabase, the normal path), a live aggregation
    pass (``"live"``), the union of both when a search forced a live pass
    (``"store+live"``), or the cold-start seed fallback (``"seed"``).
    """

    events: list[Event]
    count: int = Field(ge=0)
    source: Literal["store", "live", "store+live", "seed"]
