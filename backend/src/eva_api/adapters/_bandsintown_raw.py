"""Pydantic models of the raw Bandsintown artist-events payload.

Only the consumed fields are modelled; everything past ``id`` is ``Optional`` so a single
missing field never breaks ingestion. ``extra="ignore"`` drops the unmodelled remainder.

Modelled against the documented Bandsintown public API artist-events response
(``GET /artists/{name}/events?app_id=...`` returns a JSON **array** of events). Each event
has ``id``, ``title``, ``datetime`` (ISO local time, no offset), ``url``, a ``venue``
(``name``, ``city``, ``country``, ``latitude``, ``longitude``), and a ``lineup`` list.
``offers[].status`` exposes sold-out state. See ``bandsintown.py`` for the geo caveat.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Tolerant(BaseModel):
    model_config = ConfigDict(extra="ignore")


class BITVenue(_Tolerant):
    name: str | None = None
    city: str | None = None
    country: str | None = None
    latitude: str | float | None = None
    longitude: str | float | None = None


class BITOffer(_Tolerant):
    type: str | None = None
    status: str | None = None


class BITEvent(_Tolerant):
    id: str | None = None
    title: str | None = None
    datetime: str | None = None
    url: str | None = None
    venue: BITVenue | None = None
    lineup: list[str] = Field(default_factory=list)
    offers: list[BITOffer] = Field(default_factory=list)
