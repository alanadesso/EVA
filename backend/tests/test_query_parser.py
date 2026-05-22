"""Offline tests for the free-text query parser.

The LLM call is monkeypatched (canned JSON) and the heuristic fallback is exercised by
making the LLM raise. ``parse_query`` must never raise.
"""

from __future__ import annotations

import json

import pytest

from eva_api.aihub import AIHubConfigError
from eva_api.models.event import EventCategory
from eva_api.query import parser
from eva_api.settings import Settings


def _settings() -> Settings:
    return Settings(aihub_api_key=None)


def test_llm_path_yields_category_and_date_window(monkeypatch: pytest.MonkeyPatch) -> None:
    canned = json.dumps(
        {
            "categories": ["music"],
            "date_from": "2026-05-23T00:00:00Z",
            "date_to": "2026-05-24T23:59:59Z",
            "near": None,
            "radius_km": None,
            "text": "jazz",
        }
    )

    def fake_chat(prompt: str, settings: Settings | None = None) -> str:
        assert "jazz concert this weekend" in prompt
        return f"```json\n{canned}\n```"

    monkeypatch.setattr(parser.aihub, "chat", fake_chat)

    query = parser.parse_query("jazz concert this weekend", _settings())

    assert query.categories == [EventCategory.MUSIC]
    assert query.date_from is not None
    assert query.date_to is not None
    assert query.date_from < query.date_to
    # All datetimes are aware UTC.
    assert query.date_from.tzinfo is not None
    assert query.date_from.utcoffset().total_seconds() == 0


def test_unknown_category_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    canned = json.dumps({"categories": ["music", "not_a_category"], "text": None})
    monkeypatch.setattr(parser.aihub, "chat", lambda p, s=None: canned)

    query = parser.parse_query("something musical", _settings())
    assert query.categories == [EventCategory.MUSIC]


def test_heuristic_fallback_when_chat_raises_config_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(prompt: str, settings: Settings | None = None) -> str:
        raise AIHubConfigError("no key")

    monkeypatch.setattr(parser.aihub, "chat", boom)

    query = parser.parse_query("jazz concert this weekend", _settings())
    # Heuristic keyword match picks up music; relative-date words give a window.
    assert EventCategory.MUSIC in query.categories
    assert query.date_from is not None
    assert query.date_to is not None
    assert query.text == "jazz concert this weekend"


def test_heuristic_fallback_when_chat_raises_generic_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(prompt: str, settings: Settings | None = None) -> str:
        raise RuntimeError("network down")

    monkeypatch.setattr(parser.aihub, "chat", boom)

    query = parser.parse_query("art exhibition today", _settings())
    assert EventCategory.ART in query.categories
    assert query.date_from is not None


def test_malformed_json_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(parser.aihub, "chat", lambda p, s=None: "not json at all")
    query = parser.parse_query("theatre play next week", _settings())
    assert EventCategory.THEATRE in query.categories
    assert query.date_from is not None


def test_blank_input_returns_empty_query() -> None:
    empty = parser.parse_query("   ", _settings())
    assert empty.categories == []
    assert empty.date_from is None
    assert empty.date_to is None
    assert empty.text is None


def test_parse_query_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        parser.aihub,
        "chat",
        lambda p, s=None: (_ for _ in ()).throw(ValueError("boom")),
    )
    # Should not raise for any of these.
    for text in ["", "music", "weird \x00 input", "festival tonight near me"]:
        parser.parse_query(text, _settings())
