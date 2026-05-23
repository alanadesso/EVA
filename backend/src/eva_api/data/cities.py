"""City presets for the PoC location picker.

Lugano-first, but the app supports multiple cities so events can be ingested and served
per locality. Coordinates are city centres; ``radius_km`` is the default geo prefilter
the ingestion adapters use (CLAUDE.md: prefilter by geography). Adding a city later is a
single entry here + a mirror in ``frontend/src/lib/cities.ts``.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class City(BaseModel):
    """A serveable locality. Identified by a stable lowercase id used in the URL/query."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    country: str  # ISO 3166-1 alpha-2
    latitude: float
    longitude: float
    radius_km: int
    timezone: str  # IANA, e.g. "Europe/Zurich"


CITIES: dict[str, City] = {
    "lugano": City(
        id="lugano",
        name="Lugano",
        country="CH",
        latitude=46.0037,
        longitude=8.9511,
        radius_km=25,
        timezone="Europe/Zurich",
    ),
    "basel": City(
        id="basel",
        name="Basel",
        country="CH",
        latitude=47.5596,
        longitude=7.5886,
        radius_km=25,
        timezone="Europe/Zurich",
    ),
    "milano": City(
        id="milano",
        name="Milano",
        country="IT",
        latitude=45.4642,
        longitude=9.1900,
        radius_km=30,
        timezone="Europe/Rome",
    ),
}


def get_city(city_id: str | None) -> City | None:
    """Lookup a city by id (case-insensitive). Returns ``None`` for unknown ids."""
    if not city_id:
        return None
    return CITIES.get(city_id.strip().lower())
