"""Pydantic models of the Eventfrog Public API V1 response shapes.

Modelled against the official OpenAPI spec at https://docs.api.eventfrog.net/
(``openapi/publicapi-v1/bundle.yaml``). The base server is ``https://api.eventfrog.net``
and the two endpoints we consume are:

* ``GET /public/v1/events`` — paged list of public events.
* ``GET /public/v1/locations?id=...&id=...`` — batch lookup of locations referenced by
  the events' ``locationIds`` field (the events endpoint does NOT embed location details).

Tolerant by design (``extra="ignore"``, almost everything ``Optional``) so a future
schema addition on Eventfrog's side doesn't break ingestion. The required surface is
narrow on purpose: only the fields the canonical ``Event`` actually needs.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

# i18n dict {"de": "...", "en": "...", "fr": "..."} — keys vary, values may be null.
EFI18n = dict[str, str | None]


class _Tolerant(BaseModel):
    model_config = ConfigDict(extra="ignore")


class EFImage(_Tolerant):
    """``Image`` schema referenced by ``Event.emblemToShow`` and ``Location.img``."""

    url: str | None = None
    width: int | None = None
    height: int | None = None


class EFEvent(_Tolerant):
    """A single event from ``/public/v1/events``. Field names match the OpenAPI spec."""

    id: str | None = None
    rubricId: int | None = None
    title: EFI18n | None = None
    url: str | None = None
    begin: str | None = None  # ISO-8601 date-time with offset
    end: str | None = None
    cancelled: bool | None = None
    soldOut: bool | None = None
    visible: bool | None = None
    published: bool | None = None
    locationIds: list[str] = Field(default_factory=list)
    locationAlias: EFI18n | None = None
    shortDescription: EFI18n | None = None
    descriptionAsHTML: EFI18n | None = None
    emblemToShow: EFImage | None = None
    organizerName: str | None = None


class EFEventsResponse(_Tolerant):
    """``Events`` wrapper: ``{"totalNumberOfResources": int, "events": [Event]}``."""

    totalNumberOfResources: int = 0
    events: list[EFEvent] = Field(default_factory=list)


class EFLocation(_Tolerant):
    """A single location from ``/public/v1/locations`` — provides venue name + coords."""

    id: str | None = None
    title: EFI18n | None = None
    city: str | None = None
    lat: float | None = None
    lng: float | None = None
    addressLine: str | None = None
    country: str | None = None
    websiteUrl: str | None = None


class EFLocationsResponse(_Tolerant):
    """``Locations`` wrapper: ``{"totalNumberOfResources": int, "locations": [Location]}``."""

    totalNumberOfResources: int = 0
    locations: list[EFLocation] = Field(default_factory=list)
