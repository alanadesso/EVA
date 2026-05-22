"""Pydantic models of the raw Songkick ``events.json`` payload.

Only the fields the adapter consumes are modelled; everything past the event ``id`` is
``Optional`` so one missing field never breaks ingestion. ``extra="ignore"`` drops the
unmodelled remainder.

Modelled against the documented Songkick API v3.0 response shape
(``resultsPage.results.event[]``): each event has ``id``, ``displayName``, ``type``,
``status``, ``uri`` (the public event page), a ``start`` block (``date`` + optional
``datetime`` + ``time``), and a ``venue`` (``displayName``, ``lat``, ``lng``,
``metroArea.displayName``). See the access caveat in ``songkick.py``.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Tolerant(BaseModel):
    model_config = ConfigDict(extra="ignore")


class SKMetroArea(_Tolerant):
    displayName: str | None = None  # noqa: N815 — mirrors the upstream camelCase key.


class SKVenue(_Tolerant):
    displayName: str | None = None  # noqa: N815
    lat: float | None = None
    lng: float | None = None
    metroArea: SKMetroArea | None = None  # noqa: N815


class SKStart(_Tolerant):
    date: str | None = None
    datetime: str | None = None
    time: str | None = None


class SKEvent(_Tolerant):
    id: int | str | None = None
    displayName: str | None = None  # noqa: N815
    type: str | None = None
    status: str | None = None
    uri: str | None = None
    start: SKStart | None = None
    venue: SKVenue | None = None


class SKResults(_Tolerant):
    event: list[SKEvent] = Field(default_factory=list)


class SKResultsPage(_Tolerant):
    results: SKResults | None = None
    status: str | None = None
    totalEntries: int | None = None  # noqa: N815


class SKResponse(_Tolerant):
    resultsPage: SKResultsPage | None = None  # noqa: N815
