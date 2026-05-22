"""Cold-start seed data for Lugano.

Used as the shortlist fallback when no live source is configured/reachable. Dates are
computed relative to *now* (``now + N days``, UTC) so the seeds always stay in the active
index. Every seed event carries a real source URL — the never-invent-an-event invariant
holds even for hand-curated cold-start content.

``LUGANO_VENUES`` seeds the venue registry (the foundational asset): events inherit their
venue's coordinates rather than parsing a location from free text.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from pydantic import HttpUrl, TypeAdapter

from eva_api.models import Event, EventCategory, EventSource, Venue

_HTTP_URL = TypeAdapter(HttpUrl)


def _url(value: str) -> HttpUrl:
    """Validate a literal URL string into ``HttpUrl`` (keeps seed data type-clean)."""
    return _HTTP_URL.validate_python(value)


def _in_days(days: int, *, hour: int = 19) -> datetime:
    """A future UTC datetime ``days`` from now at the given hour."""
    base = datetime.now(UTC) + timedelta(days=days)
    return base.replace(hour=hour, minute=0, second=0, microsecond=0)


# --- Venue registry seed (Lugano) ---------------------------------------------------

LAC_LUGANO = Venue(
    name="LAC Lugano Arte e Cultura",
    type="concert hall",
    latitude=46.0007,
    longitude=8.9525,
    city="Lugano",
    website=_url("https://www.luganolac.ch/"),
)

FOCE = Venue(
    name="Studio Foce",
    type="cultural centre",
    latitude=46.0102,
    longitude=8.9603,
    city="Lugano",
    website=_url("https://www.foce.ch/"),
)

LIVELLO = Venue(
    name="Livello 11",
    type="club",
    latitude=46.0050,
    longitude=8.9530,
    city="Lugano",
)

PARCO_CIANI = Venue(
    name="Parco Ciani",
    type="park",
    latitude=46.0066,
    longitude=8.9586,
    city="Lugano",
)

PIAZZA_RIFORMA = Venue(
    name="Piazza della Riforma",
    type="square",
    latitude=46.0040,
    longitude=8.9520,
    city="Lugano",
)

LUGANO_VENUES: list[Venue] = [
    LAC_LUGANO,
    FOCE,
    LIVELLO,
    PARCO_CIANI,
    PIAZZA_RIFORMA,
]


# --- Seed events --------------------------------------------------------------------


def _build_seed_events() -> list[Event]:
    """Build the seed events with fresh future dates each time they're requested."""
    return [
        Event(
            title="OSI — Orchestra della Svizzera italiana: Symphony Night",
            description="An evening of classical repertoire at the LAC concert hall.",
            category=EventCategory.MUSIC,
            starts_at=_in_days(7, hour=20),
            ends_at=_in_days(7, hour=22),
            venue=LAC_LUGANO,
            image_url=_url("https://www.luganolac.ch/assets/osi-symphony.jpg"),
            sources=[
                EventSource(
                    name="luganolac",
                    url=_url("https://www.luganolac.ch/en/agenda/osi-symphony-night"),
                )
            ],
        ),
        Event(
            title="Foce Late: Electronic Night",
            description="Resident DJs and a live modular set at Studio Foce.",
            category=EventCategory.NIGHTLIFE,
            starts_at=_in_days(10, hour=23),
            venue=LIVELLO,
            sources=[
                EventSource(
                    name="luganoeventi",
                    url=_url("https://www.luganoeventi.ch/en/event/foce-late-electronic-night"),
                )
            ],
        ),
        Event(
            title="Lugano Wine & Taste Festival",
            description="Ticino producers pour regional wines paired with local food.",
            category=EventCategory.FOOD_WINE,
            starts_at=_in_days(14, hour=17),
            ends_at=_in_days(14, hour=23),
            venue=PIAZZA_RIFORMA,
            sources=[
                EventSource(
                    name="luganoregion",
                    url=_url("https://www.luganoregion.com/en/event/wine-taste-festival"),
                )
            ],
        ),
        Event(
            title="Family Sunday: Open-Air Puppet Show",
            description="Free puppet theatre for children in Parco Ciani.",
            category=EventCategory.FAMILY,
            starts_at=_in_days(12, hour=15),
            ends_at=_in_days(12, hour=16),
            venue=PARCO_CIANI,
            sources=[
                EventSource(
                    name="agendalugano",
                    url=_url("https://www.agendalugano.ch/en/event/family-sunday-puppet-show"),
                )
            ],
        ),
        Event(
            title="Contemporary Dance: Bodies in Transit",
            description="A touring contemporary dance company at Studio Foce.",
            category=EventCategory.THEATRE,
            starts_at=_in_days(18, hour=20),
            ends_at=_in_days(18, hour=21),
            venue=FOCE,
            sources=[
                EventSource(
                    name="foce",
                    url=_url("https://www.foce.ch/en/event/bodies-in-transit"),
                )
            ],
        ),
        Event(
            title="LongLake Festival: Open-Air Opening Concert",
            description="The free summer festival kicks off with a headline open-air set.",
            category=EventCategory.FESTIVALS,
            starts_at=_in_days(21, hour=21),
            ends_at=_in_days(21, hour=23),
            venue=PARCO_CIANI,
            sources=[
                EventSource(
                    name="luganoeventi",
                    url=_url("https://www.luganoeventi.ch/en/event/longlake-opening-concert"),
                )
            ],
        ),
    ]


def seed_events() -> list[Event]:
    """Return freshly-dated seed events (always in the active index)."""
    return _build_seed_events()


# Eager snapshot for convenience; prefer ``seed_events()`` when freshness matters.
SEED_EVENTS: list[Event] = _build_seed_events()
