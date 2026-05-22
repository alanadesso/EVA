"""Pydantic models of the raw Ticketmaster Discovery v2 ``events.json`` payload.

Only the fields the adapter consumes are modelled, and everything beyond the event ``id``
is ``Optional`` — upstream payloads are inconsistent and one missing field must never break
ingestion (the adapter skips records it cannot normalize). ``extra="ignore"`` lets the
large unmodelled remainder of the payload pass through harmlessly.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Tolerant(BaseModel):
    model_config = ConfigDict(extra="ignore")


class TMCity(_Tolerant):
    name: str | None = None


class TMLocation(_Tolerant):
    latitude: str | None = None
    longitude: str | None = None


class TMVenue(_Tolerant):
    name: str | None = None
    city: TMCity | None = None
    location: TMLocation | None = None


class TMEmbeddedVenues(_Tolerant):
    venues: list[TMVenue] = Field(default_factory=list)


class TMImage(_Tolerant):
    url: str | None = None


class TMStart(_Tolerant):
    date_time: str | None = Field(default=None, alias="dateTime")
    local_date: str | None = Field(default=None, alias="localDate")


class TMStatus(_Tolerant):
    code: str | None = None


class TMDates(_Tolerant):
    start: TMStart | None = None
    status: TMStatus | None = None


class TMSegment(_Tolerant):
    name: str | None = None


class TMClassification(_Tolerant):
    segment: TMSegment | None = None


class TMEvent(_Tolerant):
    id: str
    name: str | None = None
    url: str | None = None
    dates: TMDates | None = None
    classifications: list[TMClassification] = Field(default_factory=list)
    images: list[TMImage] = Field(default_factory=list)
    embedded: TMEmbeddedVenues | None = Field(default=None, alias="_embedded")


class TMEmbeddedEvents(_Tolerant):
    events: list[TMEvent] = Field(default_factory=list)


class TMResponse(_Tolerant):
    embedded: TMEmbeddedEvents | None = Field(default=None, alias="_embedded")
