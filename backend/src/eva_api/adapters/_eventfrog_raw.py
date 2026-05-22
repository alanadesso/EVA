"""Pydantic models of the raw Eventfrog events payload (best-effort shape).

Eventfrog is the largest Swiss event calendar and EVA's primary partnership target, but
its API is **not openly documented** — access is partner/account-gated (see the caveat in
``eventfrog.py``). These models therefore describe a *best-effort* normalized shape based
on the public listing fields Eventfrog exposes (title, ISO start/end, venue with address +
coordinates, category, a public event ``link``, an image). They are deliberately tolerant
(``extra="ignore"``, almost everything ``Optional``) so the adapter degrades gracefully and
can be re-aligned to the real schema once a partner key + spec are in hand without touching
call sites.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Tolerant(BaseModel):
    model_config = ConfigDict(extra="ignore")


class EFLocation(_Tolerant):
    name: str | None = None
    city: str | None = None
    latitude: float | None = None
    longitude: float | None = None


class EFEvent(_Tolerant):
    id: str | None = None
    title: str | None = None
    # ISO 8601 start/end (assumed UTC or offset-bearing; naive treated as UTC).
    start: str | None = None
    end: str | None = None
    category: str | None = None
    status: str | None = None
    link: str | None = None
    image: str | None = None
    location: EFLocation | None = None


class EFResponse(_Tolerant):
    # Eventfrog list responses are assumed to wrap events under "events"; the adapter also
    # accepts a bare top-level array for resilience.
    events: list[EFEvent] = Field(default_factory=list)
