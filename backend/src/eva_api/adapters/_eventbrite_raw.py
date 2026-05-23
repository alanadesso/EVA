"""Pydantic models of the Eventbrite API V3 response shapes (best-effort, tolerant).

Modelled against the documented endpoint
``GET https://www.eventbriteapi.com/v3/organizations/{organization_id}/events/?expand=venue,category``
(see https://www.eventbrite.com/platform/api). Eventbrite's *public event search*
(``/events/search/``) was deprecated in 2020 and the only legitimate read path today is
authorized org-scoped — see ``eventbrite.py`` for the security caveat.

The models below stay deliberately tolerant (``extra="ignore"``, almost everything
``Optional``) so an additive change to the API doesn't break ingestion. Numeric fields
that Eventbrite returns as strings (``latitude``, ``longitude``) are typed as ``str | None``
and parsed defensively in the adapter.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Tolerant(BaseModel):
    model_config = ConfigDict(extra="ignore")


class EBMultipartText(_Tolerant):
    """Eventbrite's ``{"text": "...", "html": "..."}`` rich-text shape."""

    text: str | None = None
    html: str | None = None


class EBDateTime(_Tolerant):
    """``{"utc": "...", "local": "...", "timezone": "..."}``. We prefer ``utc``."""

    utc: str | None = None
    local: str | None = None
    timezone: str | None = None


class EBLogo(_Tolerant):
    """Hero/poster image. ``url`` is the canonical bitmap; ``original.url`` is the source."""

    url: str | None = None


class EBAddress(_Tolerant):
    address_1: str | None = None
    address_2: str | None = None
    city: str | None = None
    region: str | None = None
    country: str | None = None
    postal_code: str | None = None
    # Eventbrite returns lat/long as strings (e.g. "46.0037"); parsed in the adapter.
    latitude: str | None = None
    longitude: str | None = None


class EBVenue(_Tolerant):
    """Embedded venue when the events list is fetched with ``expand=venue``."""

    id: str | None = None
    name: str | None = None
    address: EBAddress | None = None


class EBCategory(_Tolerant):
    """Embedded category when fetched with ``expand=category``."""

    id: str | None = None
    name: str | None = None
    short_name: str | None = None


class EBEvent(_Tolerant):
    """A single event from ``/v3/organizations/{org_id}/events/``."""

    id: str | None = None
    name: EBMultipartText | None = None
    description: EBMultipartText | None = None
    url: str | None = None
    start: EBDateTime | None = None
    end: EBDateTime | None = None
    status: str | None = None  # live | started | ended | completed | canceled | draft
    online_event: bool | None = None
    logo: EBLogo | None = None
    venue: EBVenue | None = None
    category: EBCategory | None = None
    category_id: str | None = None  # populated even when ``expand=category`` is omitted


class EBPagination(_Tolerant):
    object_count: int | None = None
    page_number: int | None = None
    page_size: int | None = None
    has_more_items: bool | None = None
    continuation: str | None = None


class EBEventsResponse(_Tolerant):
    """``GET .../events/`` wrapper."""

    events: list[EBEvent] = Field(default_factory=list)
    pagination: EBPagination | None = None
