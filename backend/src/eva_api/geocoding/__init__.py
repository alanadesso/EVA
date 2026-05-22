"""Open-source geocoding (Nominatim / OpenStreetMap).

A no-API-key alternative to Google Maps for the PoC (CLAUDE.md keeps Google optional).
Used to populate venue-registry coordinates so events can *inherit* their venue's
location instead of parsing free text.
"""

from __future__ import annotations

from eva_api.geocoding.nominatim import GeoResult, geocode, geocode_venue

__all__ = ["GeoResult", "geocode", "geocode_venue"]
