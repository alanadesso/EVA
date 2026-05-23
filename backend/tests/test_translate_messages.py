"""Offline tests for ``scripts/translate_messages.py``.

The ai-hub call is monkeypatched to return canned JSON so the test runs without a key
and without network. We assert the two invariants that matter:

1. The produced file is parseable JSON, has the same top-level keys as the source, and
   carries the ``__translated_by__`` idempotency marker.
2. Placeholders (``{count}``, ``{km}``, ...) are preserved end-to-end; if the model
   returns a translation that drops a placeholder, the script falls back to the English
   original rather than shipping a broken interpolation.
"""

from __future__ import annotations

import json
import sys
from collections import OrderedDict
from pathlib import Path

import pytest

# scripts/ isn't a package; make it importable so we can patch aihub.chat on the module.
_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(_SCRIPTS_DIR))

import translate_messages  # noqa: E402  (path-dependent import)


def _write_source(tmp_path: Path) -> Path:
    """A miniature en.json with two groups and two placeholders to exercise."""
    source = tmp_path / "en.json"
    source.write_text(
        json.dumps(
            OrderedDict(
                [
                    ("app", OrderedDict([("name", "EVA"), ("tagline", "Lugano events.")])),
                    (
                        "browse",
                        OrderedDict(
                            [
                                ("title", "Browse events"),
                                ("resultCount", "{count} events"),
                                ("radiusLabel", "{km} km"),
                            ]
                        ),
                    ),
                ]
            ),
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return source


def test_translate_catalog_preserves_structure_and_placeholders(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """End-to-end happy path with a canned JSON-batch reply."""
    source = _write_source(tmp_path)
    target = tmp_path / "it.json"

    def fake_chat(prompt: str, settings: object | None = None) -> str:
        # The batch prompt asks for a JSON object back; canned per group. Leaf keys
        # within a group are NOT prefixed with the group name (see _collect_leaves).
        if '"app" section' in prompt:
            return json.dumps({"name": "EVA", "tagline": "Eventi a Lugano."})
        if '"browse" section' in prompt:
            return json.dumps(
                {
                    "title": "Sfoglia eventi",
                    "resultCount": "{count} eventi",
                    "radiusLabel": "{km} km",
                }
            )
        raise AssertionError(f"unexpected prompt: {prompt[:80]}")

    monkeypatch.setattr(translate_messages.aihub, "chat", fake_chat)

    stats = translate_messages.translate_catalog(
        source=source, target=target, locale="it", language="Italian", force=False
    )

    assert target.exists()
    produced = json.loads(target.read_text(encoding="utf-8"))

    # Idempotency marker present.
    assert produced.get("__translated_by__") == "aihub"

    # Same top-level keys as the source (plus the marker).
    source_data = json.loads(source.read_text(encoding="utf-8"))
    for key in source_data:
        assert key in produced, f"missing top-level key {key!r}"

    # Translations applied.
    assert produced["app"]["tagline"] == "Eventi a Lugano."
    assert produced["browse"]["title"] == "Sfoglia eventi"

    # Placeholders preserved exactly.
    assert "{count}" in produced["browse"]["resultCount"]
    assert "{km}" in produced["browse"]["radiusLabel"]

    # Stats are sane: 5 translatable leaves, 2 batch calls, no placeholder skips.
    assert stats.translated == 5
    assert stats.skipped_placeholder == 0
    assert stats.llm_calls == 2


def test_dropped_placeholder_falls_back_to_english(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """If the model + single-string fallback both drop ``{count}``, keep English."""
    source = tmp_path / "en.json"
    source.write_text(
        json.dumps(
            OrderedDict(
                [
                    (
                        "browse",
                        OrderedDict([("resultCount", "{count} events")]),
                    )
                ]
            )
        ),
        encoding="utf-8",
    )
    target = tmp_path / "it.json"

    # Always reply without the placeholder, regardless of prompt shape.
    def fake_chat(prompt: str, settings: object | None = None) -> str:
        if prompt.rstrip().endswith("Output JSON:"):
            return json.dumps({"resultCount": "alcuni eventi"})
        return "alcuni eventi"

    monkeypatch.setattr(translate_messages.aihub, "chat", fake_chat)

    stats = translate_messages.translate_catalog(
        source=source, target=target, locale="it", language="Italian", force=False
    )

    produced = json.loads(target.read_text(encoding="utf-8"))
    # English original retained because every candidate dropped ``{count}``.
    assert produced["browse"]["resultCount"] == "{count} events"
    assert stats.skipped_placeholder == 1
    assert stats.translated == 0


def test_idempotency_marker_skips_rerun(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A second run on a marked target should not call the LLM unless --force."""
    source = _write_source(tmp_path)
    target = tmp_path / "it.json"
    target.write_text(
        json.dumps({"__translated_by__": "aihub", "app": {"name": "EVA"}}),
        encoding="utf-8",
    )

    def must_not_call(prompt: str, settings: object | None = None) -> str:
        raise AssertionError("aihub.chat must not be called on a marked target")

    monkeypatch.setattr(translate_messages.aihub, "chat", must_not_call)

    stats = translate_messages.translate_catalog(
        source=source, target=target, locale="it", language="Italian", force=False
    )
    assert stats.llm_calls == 0
    assert stats.translated == 0
