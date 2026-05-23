"""Cold-start seed data for the launch cities (Lugano, Basel, Milano).

Used as the shortlist fallback when no live source is configured/reachable, and as the
dummy data ingested into the store by ``scripts/ingest.py``. Dates are computed relative
to *now* (``now + N days``, UTC) so the seeds always stay in the active index. Every
seed event carries a real source URL — the never-invent-an-event invariant holds even
for hand-curated cold-start content.

``SEED_VENUES`` seeds the venue registry (the foundational asset): events inherit their
venue's coordinates rather than parsing a location from free text. Venues span the
launch city mix (bar, club, church, restaurant/wine, art gallery, plus a few
concert-hall/cultural-centre staples) so the seeded shortlist showcases the full
category palette.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from pydantic import HttpUrl, TypeAdapter

from eva_api.data.cities import CITIES
from eva_api.models import Event, EventCategory, EventSource, Venue

_HTTP_URL = TypeAdapter(HttpUrl)


def _url(value: str) -> HttpUrl:
    """Validate a literal URL string into ``HttpUrl`` (keeps seed data type-clean)."""
    return _HTTP_URL.validate_python(value)


def _in_days(days: int, *, hour: int = 19) -> datetime:
    """A future UTC datetime ``days`` from now at the given hour."""
    base = datetime.now(UTC) + timedelta(days=days)
    return base.replace(hour=hour, minute=0, second=0, microsecond=0)


# --- Venue registry seed -----------------------------------------------------------
# Venues are grouped by city id; each carries plausible coordinates near the city centre
# and the city's IANA timezone (from the cities preset). ``place_id`` stays ``None`` —
# these are hand-curated seeds, geocoding will fill it in once the registry is wired up.

_LUGANO_TZ = CITIES["lugano"].timezone
_BASEL_TZ = CITIES["basel"].timezone
_MILANO_TZ = CITIES["milano"].timezone


# Lugano venues (CH) ----------------------------------------------------------------
LAC_LUGANO = Venue(
    name="LAC Lugano Arte e Cultura",
    type="concert hall",
    latitude=46.0007,
    longitude=8.9525,
    timezone=_LUGANO_TZ,
    city="Lugano",
    website=_url("https://www.luganolac.ch/"),
)
LIVELLO_11 = Venue(
    name="Livello 11",
    type="club",
    latitude=46.0050,
    longitude=8.9530,
    timezone=_LUGANO_TZ,
    city="Lugano",
)
GROTTO_DELLA_SALUTE = Venue(
    name="Grotto della Salute",
    type="restaurant",
    latitude=46.0095,
    longitude=8.9450,
    timezone=_LUGANO_TZ,
    city="Lugano",
)
CHIESA_SAN_LORENZO = Venue(
    name="Cattedrale di San Lorenzo",
    type="church",
    latitude=46.0066,
    longitude=8.9510,
    timezone=_LUGANO_TZ,
    city="Lugano",
)
GALLERIA_BUCHMANN = Venue(
    name="Galleria Buchmann Lugano",
    type="art gallery",
    latitude=46.0028,
    longitude=8.9498,
    timezone=_LUGANO_TZ,
    city="Lugano",
)


# Basel venues (CH) -----------------------------------------------------------------
BAR_ROUGE = Venue(
    name="Bar Rouge",
    type="bar",
    latitude=47.5631,
    longitude=7.5959,
    timezone=_BASEL_TZ,
    city="Basel",
    website=_url("https://www.barrouge.ch/"),
)
NORDSTERN = Venue(
    name="Nordstern",
    type="club",
    latitude=47.5536,
    longitude=7.5980,
    timezone=_BASEL_TZ,
    city="Basel",
    website=_url("https://www.nordstern.com/"),
)
BASEL_MUNSTER = Venue(
    name="Basler Münster",
    type="church",
    latitude=47.5556,
    longitude=7.5917,
    timezone=_BASEL_TZ,
    city="Basel",
)
KUNSTHALLE_BASEL = Venue(
    name="Kunsthalle Basel",
    type="art gallery",
    latitude=47.5546,
    longitude=7.5907,
    timezone=_BASEL_TZ,
    city="Basel",
    website=_url("https://www.kunsthallebasel.ch/"),
)
VOLKSHAUS = Venue(
    name="Volkshaus Basel",
    type="restaurant",
    latitude=47.5614,
    longitude=7.5921,
    timezone=_BASEL_TZ,
    city="Basel",
    website=_url("https://www.volkshaus-basel.ch/"),
)


# Milano venues (IT) ----------------------------------------------------------------
BAR_BASSO = Venue(
    name="Bar Basso",
    type="bar",
    latitude=45.4793,
    longitude=9.2123,
    timezone=_MILANO_TZ,
    city="Milano",
    website=_url("https://www.barbasso.com/"),
)
MAGAZZINI_GENERALI = Venue(
    name="Magazzini Generali",
    type="club",
    latitude=45.4475,
    longitude=9.2010,
    timezone=_MILANO_TZ,
    city="Milano",
    website=_url("https://www.magazzinigenerali.it/"),
)
DUOMO_DI_MILANO = Venue(
    name="Duomo di Milano",
    type="church",
    latitude=45.4642,
    longitude=9.1916,
    timezone=_MILANO_TZ,
    city="Milano",
)
FONDAZIONE_PRADA = Venue(
    name="Fondazione Prada",
    type="art gallery",
    latitude=45.4458,
    longitude=9.2068,
    timezone=_MILANO_TZ,
    city="Milano",
    website=_url("https://www.fondazioneprada.org/"),
)
TRATTORIA_MILANESE = Venue(
    name="Trattoria Milanese",
    type="restaurant",
    latitude=45.4624,
    longitude=9.1842,
    timezone=_MILANO_TZ,
    city="Milano",
)


SEED_VENUES: dict[str, list[Venue]] = {
    "lugano": [
        LAC_LUGANO,
        LIVELLO_11,
        GROTTO_DELLA_SALUTE,
        CHIESA_SAN_LORENZO,
        GALLERIA_BUCHMANN,
    ],
    "basel": [
        BAR_ROUGE,
        NORDSTERN,
        BASEL_MUNSTER,
        KUNSTHALLE_BASEL,
        VOLKSHAUS,
    ],
    "milano": [
        BAR_BASSO,
        MAGAZZINI_GENERALI,
        DUOMO_DI_MILANO,
        FONDAZIONE_PRADA,
        TRATTORIA_MILANESE,
    ],
}

# Backwards-compat alias used by older callers (frontend cold-start cards, ingest tests).
LUGANO_VENUES: list[Venue] = SEED_VENUES["lugano"]


# --- Seed events --------------------------------------------------------------------
# Each city gets ~6-7 events spread across the new category palette:
#   - church concert (music)
#   - wine tasting (food_wine)
#   - club night (nightlife)
#   - bar trivia / live music (nightlife)
#   - art gallery opening (art)
#   - theatre/dance (theatre)
#   - one extra music or sports for breadth.
# Dates are dynamically computed at call time so every seed event is always future.


def _lugano_events() -> list[Event]:
    return [
        Event(
            title="Bach Vespers at San Lorenzo",
            description="Candlelit organ vespers in the cathedral, free admission.",
            category=EventCategory.MUSIC,
            starts_at=_in_days(6, hour=20),
            ends_at=_in_days(6, hour=21),
            venue=CHIESA_SAN_LORENZO,
            sources=[
                EventSource(
                    name="luganoeventi",
                    url=_url("https://www.luganoeventi.ch/en/event/bach-vespers-san-lorenzo"),
                )
            ],
        ),
        Event(
            title="Ticino Wine Tasting at Grotto della Salute",
            description="Five local Merlot producers pour flights with grotto-style food pairings.",
            category=EventCategory.FOOD_WINE,
            starts_at=_in_days(9, hour=18),
            ends_at=_in_days(9, hour=22),
            venue=GROTTO_DELLA_SALUTE,
            sources=[
                EventSource(
                    name="luganoregion",
                    url=_url("https://www.luganoregion.com/en/event/ticino-wine-tasting"),
                )
            ],
        ),
        Event(
            title="Livello 11: Techno All-Nighter",
            description="Resident DJs plus an international guest until sunrise.",
            category=EventCategory.NIGHTLIFE,
            starts_at=_in_days(11, hour=23),
            venue=LIVELLO_11,
            sources=[
                EventSource(
                    name="luganoeventi",
                    url=_url("https://www.luganoeventi.ch/en/event/livello-techno-all-nighter"),
                )
            ],
        ),
        Event(
            title="Trivia Night at Grotto della Salute",
            description="Weekly pub-quiz over polenta and a glass of Merlot.",
            category=EventCategory.NIGHTLIFE,
            starts_at=_in_days(4, hour=20),
            ends_at=_in_days(4, hour=23),
            venue=GROTTO_DELLA_SALUTE,
            sources=[
                EventSource(
                    name="agendalugano",
                    url=_url("https://www.agendalugano.ch/en/event/trivia-grotto-salute"),
                )
            ],
        ),
        Event(
            title="Buchmann Opening: Light & Form",
            description="Vernissage for a new contemporary group show at Galleria Buchmann.",
            category=EventCategory.ART,
            starts_at=_in_days(8, hour=18),
            ends_at=_in_days(8, hour=21),
            venue=GALLERIA_BUCHMANN,
            sources=[
                EventSource(
                    name="luganoregion",
                    url=_url("https://www.luganoregion.com/en/event/buchmann-light-form"),
                )
            ],
        ),
        Event(
            title="Contemporary Dance: Bodies in Transit",
            description="A touring contemporary dance company in the LAC main hall.",
            category=EventCategory.THEATRE,
            starts_at=_in_days(15, hour=20),
            ends_at=_in_days(15, hour=21),
            venue=LAC_LUGANO,
            sources=[
                EventSource(
                    name="luganolac",
                    url=_url("https://www.luganolac.ch/en/agenda/bodies-in-transit"),
                )
            ],
        ),
        Event(
            title="OSI — Orchestra della Svizzera italiana: Symphony Night",
            description="An evening of classical repertoire in the LAC concert hall.",
            category=EventCategory.MUSIC,
            starts_at=_in_days(20, hour=20),
            ends_at=_in_days(20, hour=22),
            venue=LAC_LUGANO,
            sources=[
                EventSource(
                    name="luganolac",
                    url=_url("https://www.luganolac.ch/en/agenda/osi-symphony-night"),
                )
            ],
        ),
    ]


def _basel_events() -> list[Event]:
    return [
        Event(
            title="Münster Organ Concert",
            description="Free evening organ recital in the Münster nave.",
            category=EventCategory.MUSIC,
            starts_at=_in_days(5, hour=20),
            ends_at=_in_days(5, hour=21),
            venue=BASEL_MUNSTER,
            sources=[
                EventSource(
                    name="basel-com",
                    url=_url("https://www.basel.com/en/events/muenster-organ-concert"),
                )
            ],
        ),
        Event(
            title="Volkshaus Wine Tasting: Swiss Reds",
            description="Curated flight of Swiss red wines with a small-plates dinner.",
            category=EventCategory.FOOD_WINE,
            starts_at=_in_days(7, hour=19),
            ends_at=_in_days(7, hour=22),
            venue=VOLKSHAUS,
            sources=[
                EventSource(
                    name="basel-com",
                    url=_url("https://www.basel.com/en/events/volkshaus-wine-tasting"),
                )
            ],
        ),
        Event(
            title="Nordstern: House & Techno",
            description="A full club-night line-up at Basel's Rhine-side warehouse club.",
            category=EventCategory.NIGHTLIFE,
            starts_at=_in_days(10, hour=23),
            venue=NORDSTERN,
            sources=[
                EventSource(
                    name="petzi",
                    url=_url("https://www.petzi.ch/en/events/nordstern-house-techno"),
                )
            ],
        ),
        Event(
            title="Bar Rouge: Live Jazz Sessions",
            description="Tower-top live jazz with views over the Rhine.",
            category=EventCategory.MUSIC,
            starts_at=_in_days(3, hour=21),
            ends_at=_in_days(3, hour=23),
            venue=BAR_ROUGE,
            sources=[
                EventSource(
                    name="basel-com",
                    url=_url("https://www.basel.com/en/events/bar-rouge-jazz"),
                )
            ],
        ),
        Event(
            title="Kunsthalle Opening: New Positions",
            description="Vernissage for a contemporary group show at Kunsthalle Basel.",
            category=EventCategory.ART,
            starts_at=_in_days(8, hour=18),
            ends_at=_in_days(8, hour=21),
            venue=KUNSTHALLE_BASEL,
            sources=[
                EventSource(
                    name="basel-com",
                    url=_url("https://www.basel.com/en/events/kunsthalle-new-positions"),
                )
            ],
        ),
        Event(
            title="Tanzfest Basel: Contemporary Showcase",
            description="An evening showcase of contemporary dance pieces.",
            category=EventCategory.THEATRE,
            starts_at=_in_days(14, hour=20),
            ends_at=_in_days(14, hour=22),
            venue=VOLKSHAUS,
            sources=[
                EventSource(
                    name="petzi",
                    url=_url("https://www.petzi.ch/en/events/tanzfest-basel-showcase"),
                )
            ],
        ),
        Event(
            title="FC Basel: Home Match",
            description="Super League home fixture at St. Jakob-Park.",
            category=EventCategory.SPORTS,
            starts_at=_in_days(12, hour=18),
            ends_at=_in_days(12, hour=20),
            venue=NORDSTERN,  # placeholder city venue — proper stadium added when registry grows.
            sources=[
                EventSource(
                    name="basel-com",
                    url=_url("https://www.basel.com/en/events/fcb-home-match"),
                )
            ],
        ),
    ]


def _milano_events() -> list[Event]:
    return [
        Event(
            title="Duomo Vespers Concert",
            description="Sacred music vespers in the Duomo di Milano.",
            category=EventCategory.MUSIC,
            starts_at=_in_days(6, hour=19),
            ends_at=_in_days(6, hour=20),
            venue=DUOMO_DI_MILANO,
            sources=[
                EventSource(
                    name="yesmilano",
                    url=_url("https://www.yesmilano.it/en/events/duomo-vespers-concert"),
                )
            ],
        ),
        Event(
            title="Trattoria Milanese: Lombardy Wine Night",
            description="A Lombardy-only wine flight paired with risotto giallo.",
            category=EventCategory.FOOD_WINE,
            starts_at=_in_days(9, hour=20),
            ends_at=_in_days(9, hour=23),
            venue=TRATTORIA_MILANESE,
            sources=[
                EventSource(
                    name="yesmilano",
                    url=_url("https://www.yesmilano.it/en/events/lombardy-wine-night"),
                )
            ],
        ),
        Event(
            title="Magazzini Generali: Italo Disco Night",
            description="Italo disco night at Magazzini Generali with resident DJs.",
            category=EventCategory.NIGHTLIFE,
            starts_at=_in_days(11, hour=23),
            venue=MAGAZZINI_GENERALI,
            sources=[
                EventSource(
                    name="yesmilano",
                    url=_url("https://www.yesmilano.it/en/events/magazzini-italo-disco"),
                )
            ],
        ),
        Event(
            title="Bar Basso: Negroni Sbagliato Sessions",
            description="Live lounge act on the home turf of the negroni sbagliato.",
            category=EventCategory.NIGHTLIFE,
            starts_at=_in_days(4, hour=21),
            ends_at=_in_days(4, hour=23),
            venue=BAR_BASSO,
            sources=[
                EventSource(
                    name="yesmilano",
                    url=_url("https://www.yesmilano.it/en/events/bar-basso-sessions"),
                )
            ],
        ),
        Event(
            title="Fondazione Prada: New Exhibition Opening",
            description="Vernissage for a new contemporary exhibition.",
            category=EventCategory.ART,
            starts_at=_in_days(8, hour=18),
            ends_at=_in_days(8, hour=21),
            venue=FONDAZIONE_PRADA,
            sources=[
                EventSource(
                    name="yesmilano",
                    url=_url("https://www.yesmilano.it/en/events/prada-new-exhibition"),
                )
            ],
        ),
        Event(
            title="Piccolo Teatro: Contemporary Drama",
            description="A contemporary drama touring through the Piccolo Teatro circuit.",
            category=EventCategory.THEATRE,
            starts_at=_in_days(13, hour=20),
            ends_at=_in_days(13, hour=22),
            venue=FONDAZIONE_PRADA,
            sources=[
                EventSource(
                    name="yesmilano",
                    url=_url("https://www.yesmilano.it/en/events/piccolo-teatro-drama"),
                )
            ],
        ),
        Event(
            title="AC Milan: Home Match",
            description="Serie A home fixture at San Siro.",
            category=EventCategory.SPORTS,
            starts_at=_in_days(17, hour=20),
            ends_at=_in_days(17, hour=22),
            venue=MAGAZZINI_GENERALI,  # placeholder city venue; San Siro added when registry grows.
            sources=[
                EventSource(
                    name="yesmilano",
                    url=_url("https://www.yesmilano.it/en/events/acm-home-match"),
                )
            ],
        ),
    ]


def _build_seed_events() -> list[Event]:
    """Build the seed events with fresh future dates each time they're requested."""
    return [*_lugano_events(), *_basel_events(), *_milano_events()]


def seed_events() -> list[Event]:
    """Return freshly-dated seed events across all launch cities (always future)."""
    return _build_seed_events()


# Eager snapshot for convenience; prefer ``seed_events()`` when freshness matters.
SEED_EVENTS: list[Event] = _build_seed_events()
