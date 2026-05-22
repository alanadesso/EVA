"""Pydantic models of the raw PredictHQ ``/v1/events/`` payload.

Only the fields the adapter consumes are modelled, and everything beyond the event ``id``
is ``Optional`` — upstream payloads vary and one missing field must never break ingestion
(the adapter skips records it cannot normalize). ``extra="ignore"`` lets the large
unmodelled remainder of the payload pass through harmlessly.

Confirmed against the PredictHQ Events API docs (docs.predicthq.com/api/events): the
response is ``{"count", "results": [...]}`` and each event carries ``id``, ``title``,
``category``, ``start``/``end`` (ISO datetimes), ``timezone``, a GeoJSON ``geo.geometry``
(``coordinates`` in **[lon, lat]** order), and ``entities`` (venues/performers).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Tolerant(BaseModel):
    model_config = ConfigDict(extra="ignore")


class PHQGeometry(_Tolerant):
    # GeoJSON: coordinates are [longitude, latitude].
    type: str | None = None
    coordinates: list[float] | None = None


class PHQGeo(_Tolerant):
    geometry: PHQGeometry | None = None


class PHQEntity(_Tolerant):
    entity_id: str | None = None
    name: str | None = None
    type: str | None = None


class PHQEvent(_Tolerant):
    id: str
    title: str | None = None
    category: str | None = None
    start: str | None = None
    end: str | None = None
    timezone: str | None = None
    geo: PHQGeo | None = None
    entities: list[PHQEntity] = Field(default_factory=list)
    # PredictHQ has no per-event public URL; we synthesize a stable source link in the
    # adapter from the event id (the canonical PredictHQ event page).


class PHQResponse(_Tolerant):
    count: int | None = None
    results: list[PHQEvent] = Field(default_factory=list)
