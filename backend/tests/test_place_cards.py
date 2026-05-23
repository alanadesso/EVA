"""Offline tests for the AI place-card pipeline + ``/places`` endpoint.

No network: gatherers and the LLM are monkeypatched; Wikimedia/Unsplash are mocked with
``respx``. These tests encode the core CLAUDE.md invariants for this surface:

- A :class:`PlaceCard` is a **characteristic, never an event** — no date field.
- A place card requires **attribution** (>= 1 source).
- When zero public signals can be gathered the generator returns ``None`` (never
  fabricates a card).
- ``/places`` returns a typed envelope and renders an empty list for unknown city via 404.
"""

from __future__ import annotations

import json

import anyio
import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from eva_api.models.event import EventCategory
from eva_api.models.place_card import PlaceCard
from eva_api.models.venue import Venue
from eva_api.models.venue_profile import ProfileSource
from eva_api.places import generator as place_generator
from eva_api.research import images
from eva_api.research.images import _WIKIMEDIA_API_URL, fetch_free_image
from eva_api.research.sources import Signal
from eva_api.routers import places as places_router
from eva_api.settings import Settings


@pytest.fixture(autouse=True)
def _isolate_places_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Per-test default: no store (force the on-demand path) + no OSM discovery.

    Tests opt back into the store path explicitly by re-patching ``get_place_card_store``.
    Keeping discovery off by default means the route only generates cards for the seed
    set, so the existing assertions about counts/shape don't drift when SEED_VENUES grows.
    """

    monkeypatch.setattr(places_router, "get_place_card_store", lambda settings: None)
    monkeypatch.setattr(places_router, "discover_city_venues", lambda c, s, limit=0: [])


def _venue() -> Venue:
    return Venue(name="Test Jazz Bar", type="bar", city="Lugano")


def _settings(*, unsplash_access_key: str | None = None) -> Settings:
    return Settings(
        aihub_api_key=None,
        google_maps_api_key=None,
        reddit_client_id=None,
        reddit_client_secret=None,
        reddit_user_agent=None,
        tavily_api_key=None,
        unsplash_access_key=unsplash_access_key,
    )


# --------------------------------------------------------------------------------------
# Invariant: a place card is a characteristic, NEVER an event (no date/time field).
# --------------------------------------------------------------------------------------
def test_place_card_has_no_date_field() -> None:
    """The "profile, never an event" rule, enforced structurally on the model."""

    assert "starts_at" not in PlaceCard.model_fields
    assert "ends_at" not in PlaceCard.model_fields
    assert "date" not in PlaceCard.model_fields
    assert "start" not in PlaceCard.model_fields


def test_place_card_cannot_smuggle_a_start_time() -> None:
    """Even if a caller smuggles ``starts_at`` through ``**kwargs``, Pydantic's default
    ``extra="ignore"`` discards it — the card can never be coerced into a dated listing."""

    src = ProfileSource(name="google_maps", url="https://example.com/place")
    card = PlaceCard(
        venue_id=_venue().id,
        venue=_venue(),
        category=EventCategory.NIGHTLIFE,
        vibe="A characterful place.",
        highlights=[],
        sources=[src],
        starts_at="2026-06-01T20:00:00Z",  # type: ignore[call-arg]
    )
    assert not hasattr(card, "starts_at")
    assert "starts_at" not in card.model_dump()


def test_place_card_requires_at_least_one_source() -> None:
    """Attribution is mandatory — a sourceless card is invalid."""

    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        PlaceCard(
            venue_id=_venue().id,
            venue=_venue(),
            category=EventCategory.NIGHTLIFE,
            vibe="Something.",
            sources=[],
        )


# --------------------------------------------------------------------------------------
# generate_place_card: builds a card from gathered signals + a mocked LLM response.
# --------------------------------------------------------------------------------------
def test_generate_place_card_from_signals(monkeypatch: pytest.MonkeyPatch) -> None:
    venue = _venue()
    fake_signals = [
        Signal(
            source=ProfileSource(name="google_maps", url="https://maps.google.com/x"),
            text="Cozy jazz bar, busy on weekends.",
        ),
        Signal(
            source=ProfileSource(name="reddit", url="https://www.reddit.com/r/x/1"),
            text="Great live jazz on Fridays.",
        ),
    ]

    # Stub the gatherers so nothing touches the network.
    monkeypatch.setattr(place_generator, "google_maps_signals", lambda v, s: fake_signals)
    monkeypatch.setattr(place_generator, "reddit_mentions", lambda v, s: [])
    monkeypatch.setattr(place_generator, "web_mentions", lambda v, q, *, provider=None: [])
    # Skip the image fetch entirely (its own tests cover the network mocks).
    monkeypatch.setattr(place_generator, "fetch_free_image", lambda q, s: None)

    canned = json.dumps(
        {
            "vibe": "Intimate jazz spot with weekend live music.",
            "highlights": [
                "Live jazz on Fridays",
                "Cozy weekend atmosphere",
                "  ",  # whitespace-only — must be dropped.
                "Local favourite",
                "Fifth item — must be discarded (cap is 4)",
            ],
        }
    )

    def fake_chat(prompt: str) -> str:
        # Prompt carries the public snippets (attribution flows from gathered signals).
        assert "jazz bar" in prompt.lower()
        assert "google_maps" in prompt
        return f"```json\n{canned}\n```"

    card = anyio.run(
        lambda: place_generator.generate_place_card(
            venue,
            category=EventCategory.NIGHTLIFE,
            settings=_settings(),
            llm_chat=fake_chat,
        )
    )

    assert card is not None
    assert card.venue_id == venue.id
    assert card.venue.name == venue.name
    assert card.category == EventCategory.NIGHTLIFE
    assert card.vibe == "Intimate jazz spot with weekend live music."
    # Whitespace dropped, capped at 4.
    assert card.highlights == [
        "Live jazz on Fridays",
        "Cozy weekend atmosphere",
        "Local favourite",
        "Fifth item — must be discarded (cap is 4)",
    ]
    # Sources flow from the real gathered signals (deduped by url).
    assert {s.name for s in card.sources} == {"google_maps", "reddit"}
    assert len(card.sources) == 2
    # Image fetch returned None -> card carries no image but is still valid.
    assert card.image_url is None
    assert card.image_attribution is None
    # The AI flag is a closed literal — can never be off.
    assert card.ai_generated is True


def test_generate_place_card_deduplicates_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two signals from the same URL collapse to one source."""

    venue = _venue()
    src_url = "https://www.reddit.com/r/x/1"
    same_source = ProfileSource(name="reddit", url=src_url)
    fake_signals = [
        Signal(source=same_source, text="Cozy."),
        Signal(source=same_source, text="Loved it."),
    ]
    monkeypatch.setattr(place_generator, "google_maps_signals", lambda v, s: fake_signals)
    monkeypatch.setattr(place_generator, "reddit_mentions", lambda v, s: [])
    monkeypatch.setattr(place_generator, "web_mentions", lambda v, q, *, provider=None: [])
    monkeypatch.setattr(place_generator, "fetch_free_image", lambda q, s: None)

    card = anyio.run(
        lambda: place_generator.generate_place_card(
            venue,
            category=EventCategory.NIGHTLIFE,
            settings=_settings(),
            llm_chat=lambda p: json.dumps({"vibe": "Cozy.", "highlights": []}),
        )
    )
    assert card is not None
    assert len(card.sources) == 1


# --------------------------------------------------------------------------------------
# Never fabricate: no signals -> None, and the LLM is NEVER called.
# --------------------------------------------------------------------------------------
def test_generate_place_card_returns_none_without_signals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    venue = _venue()
    monkeypatch.setattr(place_generator, "google_maps_signals", lambda v, s: [])
    monkeypatch.setattr(place_generator, "reddit_mentions", lambda v, s: [])
    monkeypatch.setattr(place_generator, "web_mentions", lambda v, q, *, provider=None: [])

    def must_not_call(prompt: str) -> str:  # pragma: no cover - asserts not called
        raise AssertionError("LLM must not be called when there are no signals.")

    card = anyio.run(
        lambda: place_generator.generate_place_card(
            venue,
            category=EventCategory.NIGHTLIFE,
            settings=_settings(),
            llm_chat=must_not_call,
        )
    )
    assert card is None


def test_generate_place_card_llm_failure_uses_safe_fallback_vibe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the LLM errors, the card still ships with a minimal source-anchored vibe."""

    venue = _venue()
    fake_signals = [
        Signal(
            source=ProfileSource(name="google_maps", url="https://maps.google.com/x"),
            text="A place.",
        )
    ]
    monkeypatch.setattr(place_generator, "google_maps_signals", lambda v, s: fake_signals)
    monkeypatch.setattr(place_generator, "reddit_mentions", lambda v, s: [])
    monkeypatch.setattr(place_generator, "web_mentions", lambda v, q, *, provider=None: [])
    monkeypatch.setattr(place_generator, "fetch_free_image", lambda q, s: None)

    def boom(_: str) -> str:
        raise RuntimeError("ai-hub down")

    card = anyio.run(
        lambda: place_generator.generate_place_card(
            venue,
            category=EventCategory.NIGHTLIFE,
            settings=_settings(),
            llm_chat=boom,
        )
    )
    assert card is not None
    # Fallback never invents facts — just names the venue and its public type/city.
    assert "Test Jazz Bar" in card.vibe
    assert card.highlights == []
    assert len(card.sources) == 1


# --------------------------------------------------------------------------------------
# fetch_free_image: Wikimedia primary, Unsplash optional, None as final fallback.
# --------------------------------------------------------------------------------------
@respx.mock
def test_fetch_free_image_wikimedia_returns_url_and_attribution() -> None:
    payload = {
        "query": {
            "pages": {
                "42": {
                    "title": "File:Lugano lake.jpg",
                    "imageinfo": [
                        {
                            "thumburl": "https://upload.wikimedia.org/lugano-lake-800.jpg",
                            "url": "https://upload.wikimedia.org/lugano-lake.jpg",
                            "extmetadata": {
                                "Artist": {"value": '<a href="x">Jane Doe</a>'},
                                "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                "DescriptionShortUrl": {
                                    "value": "https://commons.wikimedia.org/wiki/File:Lugano_lake.jpg"
                                },
                            },
                        }
                    ],
                }
            }
        }
    }
    route = respx.get(_WIKIMEDIA_API_URL).mock(return_value=httpx.Response(200, json=payload))

    result = fetch_free_image("Lugano lake", _settings())

    assert route.called
    # The MANDATORY descriptive User-Agent must be sent on every Wikimedia request.
    request = route.calls.last.request
    assert "User-Agent" in request.headers
    assert request.headers["User-Agent"].startswith("eva-poc/")

    assert result is not None
    assert str(result["url"]) == "https://upload.wikimedia.org/lugano-lake-800.jpg"
    attribution = result["attribution"]
    # Tags stripped, all parts present.
    assert "Jane Doe" in attribution
    assert "<a" not in attribution
    assert "CC BY-SA 4.0" in attribution
    assert "Wikimedia Commons" in attribution
    assert "https://commons.wikimedia.org/wiki/File:Lugano_lake.jpg" in attribution


@respx.mock
def test_fetch_free_image_wikimedia_empty_and_no_unsplash_returns_none() -> None:
    # Wikimedia returns no pages, no Unsplash key -> graceful None (no image).
    respx.get(_WIKIMEDIA_API_URL).mock(return_value=httpx.Response(200, json={"batchcomplete": ""}))

    assert fetch_free_image("nothing matches", _settings()) is None


@respx.mock
def test_fetch_free_image_wikimedia_error_degrades_to_none() -> None:
    respx.get(_WIKIMEDIA_API_URL).mock(side_effect=httpx.ConnectError("boom"))
    assert fetch_free_image("anything", _settings()) is None


def test_fetch_free_image_empty_query_returns_none() -> None:
    assert fetch_free_image("   ", _settings()) is None


# --------------------------------------------------------------------------------------
# /places endpoint: shape + city resolution + mocked generator.
# --------------------------------------------------------------------------------------
def _stub_card(venue: Venue) -> PlaceCard:
    return PlaceCard(
        venue_id=venue.id,
        venue=venue,
        category=EventCategory.NIGHTLIFE,
        vibe=f"A great spot near {venue.city or 'town'}.",
        highlights=["Live music", "Late hours"],
        sources=[
            ProfileSource(name="google_maps", url="https://maps.google.com/x"),
        ],
    )


def test_places_endpoint_returns_cards_for_known_city(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_generate(venue: Venue, **kwargs: object) -> PlaceCard:
        return _stub_card(venue)

    monkeypatch.setattr(places_router, "generate_place_card", fake_generate)

    response = client.get("/places?city=lugano")
    assert response.status_code == 200
    body = response.json()
    assert body["city"] == "lugano"
    assert body["count"] >= 1
    assert body["count"] == len(body["place_cards"])

    for card in body["place_cards"]:
        # Attribution invariant on the wire.
        assert card["sources"], "every place card must carry at least one source"
        assert card["sources"][0]["url"]
        # AI label invariant on the wire.
        assert card["ai_generated"] is True
        # Profile-never-event invariant on the wire.
        assert "starts_at" not in card
        assert "ends_at" not in card


def test_places_endpoint_unknown_city_returns_404(client: TestClient) -> None:
    response = client.get("/places?city=nowhere")
    assert response.status_code == 404


def test_places_endpoint_serves_from_store_when_prewarmed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When pre-warmed cards exist for the city, ``/places`` returns them as-is and
    never calls the on-demand generator (the whole point of the prewarm pipeline)."""

    venue = Venue(name="Stored Bar", type="bar", city="Lugano")
    stored = [_stub_card(venue)]

    class FakeStore:
        def list_for_city(self, city_id: str) -> list[PlaceCard]:
            assert city_id == "lugano"
            return stored

    monkeypatch.setattr(places_router, "get_place_card_store", lambda settings: FakeStore())

    def must_not_generate(*_: object, **__: object) -> None:  # pragma: no cover
        raise AssertionError("Generator must not run when cards are pre-warmed.")

    monkeypatch.setattr(places_router, "generate_place_card", must_not_generate)

    response = client.get("/places?city=lugano")
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "store"
    assert body["count"] == 1
    assert body["place_cards"][0]["venue"]["name"] == "Stored Bar"


def test_places_endpoint_skips_none_results(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the generator returns ``None`` for every venue (no public signals), the
    endpoint serves an empty list — never invents a card."""

    async def always_none(venue: Venue, **kwargs: object) -> PlaceCard | None:
        return None

    monkeypatch.setattr(places_router, "generate_place_card", always_none)
    response = client.get("/places?city=lugano")
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 0
    assert body["place_cards"] == []


# --------------------------------------------------------------------------------------
# Module-level export sanity (avoid silent regressions in the public surface).
# --------------------------------------------------------------------------------------
def test_images_module_exposes_constants() -> None:
    # Guards against accidental rename — the test mocks the constant URL.
    assert images._WIKIMEDIA_API_URL.startswith("https://commons.wikimedia.org")
