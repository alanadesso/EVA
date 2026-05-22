"""Offline tests for the venue-profiling seam.

No network: gatherers are monkeypatched and the LLM call is injected. These tests encode
the core CLAUDE.md invariant — a venue profile is a *characteristic, never an event* — and
verify the never-fabricate rule (no signals -> ``None``).
"""

from __future__ import annotations

import json

import anyio
import pytest
from pydantic import ValidationError

from eva_api.models.event import EventCategory
from eva_api.models.venue import Venue
from eva_api.models.venue_profile import ProfileSource, VenueProfile
from eva_api.research import sources, venue_profiler
from eva_api.research.sources import Signal
from eva_api.settings import Settings


def _venue() -> Venue:
    return Venue(name="Test Jazz Bar", type="bar", city="Lugano")


def _settings() -> Settings:
    # Empty integration keys: gatherers degrade to [] unless monkeypatched.
    return Settings(
        aihub_api_key=None,
        google_maps_api_key=None,
        reddit_client_id=None,
        reddit_client_secret=None,
        reddit_user_agent=None,
    )


# --------------------------------------------------------------------------------------
# Invariant: a profile is a characteristic, NEVER an event (no date field).
# --------------------------------------------------------------------------------------
def test_profile_has_no_date_field() -> None:
    assert "starts_at" not in VenueProfile.model_fields
    assert "start" not in VenueProfile.model_fields
    assert "date" not in VenueProfile.model_fields
    assert "ends_at" not in VenueProfile.model_fields


def test_profile_cannot_smuggle_a_start_time() -> None:
    src = ProfileSource(name="google_maps", url="https://example.com/place")
    profile = VenueProfile(
        venue_id=_venue().id,
        sources=[src],
        starts_at="2026-06-01T20:00:00Z",  # type: ignore[call-arg]
    )
    # extra="ignore" by default: the smuggled field must not become an attribute,
    # so the profile can never be coerced into a dated listing.
    assert not hasattr(profile, "starts_at")
    assert "starts_at" not in profile.model_dump()


def test_profile_requires_at_least_one_source() -> None:
    with pytest.raises(ValidationError):
        VenueProfile(venue_id=_venue().id, sources=[])


# --------------------------------------------------------------------------------------
# profile_venue: builds a profile from gathered signals + a mocked LLM response.
# --------------------------------------------------------------------------------------
def test_profile_venue_builds_profile_from_signals(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setattr(venue_profiler, "google_maps_signals", lambda v, s: fake_signals)
    monkeypatch.setattr(venue_profiler, "reddit_mentions", lambda v, s: [])
    monkeypatch.setattr(venue_profiler, "web_mentions", lambda v, q, *, provider=None: [])

    canned = json.dumps(
        {
            "genres": ["jazz", "blues"],
            "typical_categories": ["music", "nightlife", "not_a_real_category"],
            "busy_days": ["Friday", "Saturday"],
            "vibe": "Intimate live-music spot.",
            "confidence": 0.82,
        }
    )

    def fake_chat(prompt: str) -> str:
        # The prompt must carry the public snippets (attribution flows downstream).
        assert "jazz bar" in prompt.lower()
        return f"Here you go:\n```json\n{canned}\n```"

    profile = anyio.run(
        lambda: venue_profiler.profile_venue(venue, _settings(), llm_chat=fake_chat)
    )

    assert profile is not None
    assert profile.venue_id == venue.id
    # Sources are always populated from the real gathered signals.
    assert len(profile.sources) == 2
    assert {s.name for s in profile.sources} == {"google_maps", "reddit"}
    # Categories mapped to valid enums; the bogus one is dropped.
    assert profile.typical_categories == [EventCategory.MUSIC, EventCategory.NIGHTLIFE]
    for cat in profile.typical_categories:
        assert isinstance(cat, EventCategory)
    assert profile.genres == ["jazz", "blues"]
    assert profile.busy_days == ["friday", "saturday"]
    assert profile.vibe == "Intimate live-music spot."
    assert 0.0 <= profile.confidence <= 1.0
    assert profile.confidence == pytest.approx(0.82)


def test_profile_venue_clamps_out_of_range_confidence(monkeypatch: pytest.MonkeyPatch) -> None:
    venue = _venue()
    sig = [
        Signal(
            source=ProfileSource(name="google_maps", url="https://maps.google.com/x"),
            text="A place.",
        )
    ]
    monkeypatch.setattr(venue_profiler, "google_maps_signals", lambda v, s: sig)
    monkeypatch.setattr(venue_profiler, "reddit_mentions", lambda v, s: [])
    monkeypatch.setattr(venue_profiler, "web_mentions", lambda v, q, *, provider=None: [])

    canned = json.dumps(
        {
            "genres": [],
            "typical_categories": [],
            "busy_days": [],
            "vibe": None,
            "confidence": 5.0,
        }
    )
    profile = anyio.run(
        lambda: venue_profiler.profile_venue(venue, _settings(), llm_chat=lambda p: canned)
    )
    assert profile is not None
    assert profile.confidence == 1.0


# --------------------------------------------------------------------------------------
# Never fabricate: no signals -> None.
# --------------------------------------------------------------------------------------
def test_profile_venue_returns_none_without_signals(monkeypatch: pytest.MonkeyPatch) -> None:
    venue = _venue()
    monkeypatch.setattr(venue_profiler, "google_maps_signals", lambda v, s: [])
    monkeypatch.setattr(venue_profiler, "reddit_mentions", lambda v, s: [])
    monkeypatch.setattr(venue_profiler, "web_mentions", lambda v, q, *, provider=None: [])

    def must_not_call(prompt: str) -> str:  # pragma: no cover - asserts it isn't called
        raise AssertionError("LLM must not be called when there are no signals.")

    profile = anyio.run(
        lambda: venue_profiler.profile_venue(venue, _settings(), llm_chat=must_not_call)
    )
    assert profile is None


# --------------------------------------------------------------------------------------
# Gatherers degrade gracefully when integrations are unconfigured.
# --------------------------------------------------------------------------------------
def test_reddit_without_credentials_returns_empty() -> None:
    assert sources.reddit_mentions(_venue(), _settings()) == []


def test_google_maps_without_key_returns_empty() -> None:
    assert sources.google_maps_signals(_venue(), _settings()) == []


def test_null_web_search_provider_returns_empty() -> None:
    assert sources.web_mentions(_venue(), "Test Jazz Bar Lugano") == []
    assert isinstance(sources.NullWebSearchProvider(), sources.WebSearchProvider)
