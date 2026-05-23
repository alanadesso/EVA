"""Auto-translate the frontend i18n catalog via the EVA ``ai-hub`` layer.

CLAUDE.md ships English-only at launch but mandates an i18n-ready scaffold so IT (the
primary Lugano locale), DE, and FR can be added without refactor. This one-off script
takes the canonical ``frontend/messages/en.json`` and produces a parallel Italian
catalog ``frontend/messages/it.json`` by routing every leaf string through
:func:`eva_api.aihub.chat` — the single centralized LLM boundary.

Design notes:

- **Order-preserving JSON.** ``object_pairs_hook=OrderedDict`` keeps key order identical
  to ``en.json``; the frontend message provider keys off identical tree shape.
- **Batched by top-level group.** Each top-level key (``app``, ``nav``, ``browse``...)
  is translated in a single LLM call as a JSON object so we make ~12 calls instead of
  ~100. If a batch fails to parse, we fall back to per-string translation for that group.
- **Placeholder integrity.** ICU placeholders like ``{count}``, ``{km}``, ``{date}``
  must survive round-trip. If a translation drops or mangles a placeholder, we keep the
  English original for that key and log a warning — never ship a broken interpolation.
- **Idempotent.** A ``__translated_by__`` marker at the top level guards against
  accidental re-runs (which would burn AI Hub tokens). Pass ``--force`` to overwrite.

Run from ``backend/``::

    uv run python scripts/translate_messages.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import OrderedDict
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from eva_api import aihub

# Repo root = backend/.. (this file is backend/scripts/translate_messages.py).
_REPO_ROOT = Path(__file__).resolve().parents[2]

# Idempotency marker stored at the top level of the produced catalog.
_TRANSLATED_MARKER_KEY = "__translated_by__"
_TRANSLATED_MARKER_VALUE = "aihub"

# ICU-style placeholder pattern. Matches ``{name}`` / ``{count}`` etc; deliberately does
# not match ``{plural, =0 {...}}`` because en.json doesn't use ICU plurals yet.
_PLACEHOLDER_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")

# Type alias: a (possibly nested) JSON message tree. We keep it explicit so pyright
# knows leaves can be ``str`` (translatable) or ``OrderedDict`` (recurse).
type MessageTree = OrderedDict[str, Any]


def _extract_placeholders(text: str) -> set[str]:
    """Return the set of ICU placeholders present in ``text``."""
    return set(_PLACEHOLDER_RE.findall(text))


def _build_group_prompt(group_name: str, language: str, payload: Mapping[str, str]) -> str:
    """Prompt that asks the model to translate a flat key->string map as JSON.

    We constrain the output shape hard so we can ``json.loads`` the reply. The
    placeholder rule is restated because the model sometimes localises them otherwise.
    """
    payload_json = json.dumps(payload, ensure_ascii=False, indent=2)
    return (
        f"You are translating UI strings for a Lugano events app from English to {language}.\n"
        f"Translate every value in the JSON object below into {language}.\n"
        "RULES:\n"
        "- Preserve placeholders like {count}, {km}, {date}, {name}, {title}, {source},"
        " {remaining}, {total} EXACTLY. Do NOT translate the contents of curly braces.\n"
        "- Keep the same JSON keys; only translate the values.\n"
        "- Keep brand/product names (\"EVA\") and proper nouns (\"Lugano\", \"OpenStreetMap\","
        " \"Italiano\", \"English\") unchanged.\n"
        '- Return ONLY a valid JSON object with the same keys, no markdown fences, no'
        " commentary.\n"
        f'- Context: this is the "{group_name}" section of the UI.\n'
        "\n"
        f"Input JSON:\n{payload_json}\n"
        "\n"
        "Output JSON:"
    )


def _build_single_prompt(english: str, language: str) -> str:
    """Prompt for the per-string fallback path."""
    return (
        f"You are translating UI strings for a Lugano events app from English to {language}.\n"
        f"Translate the following English string into {language}. Preserve placeholders like"
        " {count}, {km}, {date} EXACTLY (do not translate inside braces). Return ONLY the"
        f" {language} translation, no quotes, no explanation, no surrounding text.\n"
        f"English: {english}\n"
        f"{language}:"
    )


def _strip_code_fence(text: str) -> str:
    """Some models still wrap JSON in ```json ... ``` despite the instructions."""
    stripped = text.strip()
    if stripped.startswith("```"):
        # Drop the opening fence (and optional ``json`` tag) plus the closing fence.
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def _clean_single(text: str) -> str:
    """Trim a single-string LLM reply: strip whitespace and accidental quoting."""
    cleaned = text.strip()
    # Models sometimes wrap the translation in quotes despite being told not to.
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {'"', "'", "“"}:
        cleaned = cleaned[1:-1].strip()
    # Drop a leading "Italian:" / "{language}:" the model occasionally echoes back.
    cleaned = re.sub(r"^[A-Za-z]+:\s*", "", cleaned, count=1)
    return cleaned


def _placeholders_ok(source: str, translation: str) -> bool:
    """A translation is valid only if every source placeholder appears in it."""
    src_ph = _extract_placeholders(source)
    if not src_ph:
        return True
    return src_ph.issubset(_extract_placeholders(translation))


def _collect_leaves(tree: Mapping[str, Any], prefix: str = "") -> list[tuple[str, str]]:
    """Flatten nested message tree into ``(dotted_path, english_value)`` pairs."""
    out: list[tuple[str, str]] = []
    for key, value in tree.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, Mapping):
            out.extend(_collect_leaves(value, path))
        elif isinstance(value, str):
            out.append((path, value))
        # Non-string leaves (numbers, bools, lists) are not expected in our catalog;
        # if they ever appear we leave them untouched in the output tree.
    return out


class TranslationStats:
    """Tiny accumulator we print at the end for an at-a-glance summary."""

    def __init__(self) -> None:
        self.translated: int = 0
        self.skipped_placeholder: int = 0
        self.llm_calls: int = 0


def _translate_group(
    group_name: str,
    group_tree: Mapping[str, Any],
    language: str,
    stats: TranslationStats,
) -> OrderedDict[str, Any]:
    """Translate one top-level group in a single LLM call, with fallbacks.

    Strategy:
    1. Flatten the group's leaves into ``{dotted_path: english}``.
    2. Ask the model for a JSON map back, parse it, and check placeholder integrity.
    3. If JSON parsing fails or any leaf is missing/mangled, fall back to a per-string
       call for the affected leaves. This bounds cost (one batch call + at most a few
       singles) while still self-healing on a flaky reply.
    """
    leaves = _collect_leaves(group_tree)
    if not leaves:
        # Empty subtree — nothing to translate; return a deep copy of the structure.
        return _deep_copy_tree(group_tree)

    flat_payload = OrderedDict((path, english) for path, english in leaves)
    prompt = _build_group_prompt(group_name, language, flat_payload)

    translated_flat: dict[str, str] = {}
    try:
        reply = aihub.chat(prompt)
        stats.llm_calls += 1
        parsed = json.loads(_strip_code_fence(reply))
        if not isinstance(parsed, dict):
            raise ValueError(f"expected JSON object, got {type(parsed).__name__}")
        translated_flat = {str(k): str(v) for k, v in parsed.items() if isinstance(v, str)}
    except (json.JSONDecodeError, ValueError, KeyError) as exc:
        print(
            f"  ! batch parse failed for group '{group_name}' ({exc}); falling back per-string",
            file=sys.stderr,
        )
        translated_flat = {}

    # Fill any missing / placeholder-broken leaves via per-string calls.
    for path, english in leaves:
        candidate = translated_flat.get(path)
        if candidate is None or not _placeholders_ok(english, candidate):
            try:
                reply = aihub.chat(_build_single_prompt(english, language))
                stats.llm_calls += 1
                candidate = _clean_single(reply)
            except Exception as exc:  # network / config — keep the English fallback.
                print(
                    f"  ! single-string call failed for {path!r}: {exc}",
                    file=sys.stderr,
                )
                candidate = english
            translated_flat[path] = candidate

    # Final validation pass; demote unfixable placeholder mismatches to English.
    for path, english in leaves:
        if not _placeholders_ok(english, translated_flat[path]):
            print(
                f"  ! placeholder mismatch for {path!r}; keeping English original",
                file=sys.stderr,
            )
            translated_flat[path] = english
            stats.skipped_placeholder += 1
        else:
            stats.translated += 1

    # Reassemble in the source tree's shape and key order.
    return _rebuild_tree(group_tree, translated_flat)


def _deep_copy_tree(tree: Mapping[str, Any]) -> OrderedDict[str, Any]:
    """Order-preserving deep copy used when a subtree has no translatable leaves."""
    out: OrderedDict[str, Any] = OrderedDict()
    for key, value in tree.items():
        if isinstance(value, Mapping):
            out[key] = _deep_copy_tree(value)
        else:
            out[key] = value
    return out


def _rebuild_tree(
    template: Mapping[str, Any],
    translated_flat: Mapping[str, str],
    prefix: str = "",
) -> OrderedDict[str, Any]:
    """Rebuild a tree shaped like ``template`` with leaves swapped in from the flat map."""
    out: OrderedDict[str, Any] = OrderedDict()
    for key, value in template.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, Mapping):
            out[key] = _rebuild_tree(value, translated_flat, path)
        elif isinstance(value, str):
            out[key] = translated_flat.get(path, value)
        else:
            out[key] = value
    return out


def translate_catalog(
    source: Path,
    target: Path,
    locale: str,
    language: str,
    force: bool,
) -> TranslationStats:
    """Translate ``source`` (English) into ``target`` (``language``)."""
    if not source.exists():
        raise FileNotFoundError(f"source catalog not found: {source}")

    if target.exists() and not force:
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
            if (
                isinstance(existing, dict)
                and existing.get(_TRANSLATED_MARKER_KEY) == _TRANSLATED_MARKER_VALUE
            ):
                print(
                    f"target {target} already marked translated; pass --force to overwrite.",
                )
                stats = TranslationStats()
                return stats
        except json.JSONDecodeError:
            # Existing file is unreadable — proceed and overwrite.
            pass

    source_tree: MessageTree = json.loads(
        source.read_text(encoding="utf-8"), object_pairs_hook=OrderedDict
    )

    stats = TranslationStats()
    translated: OrderedDict[str, Any] = OrderedDict()
    # Marker first so a partial write is still identifiable as machine-translated.
    translated[_TRANSLATED_MARKER_KEY] = _TRANSLATED_MARKER_VALUE

    top_level_groups = [k for k in source_tree if not k.startswith("__")]
    for group_name in top_level_groups:
        value = source_tree[group_name]
        print(f"  - translating group '{group_name}' ({locale})...")
        if isinstance(value, Mapping):
            translated[group_name] = _translate_group(group_name, value, language, stats)
        elif isinstance(value, str):
            # Top-level scalar string (none today, but we handle it).
            wrapped = _translate_group(
                group_name, OrderedDict([(group_name, value)]), language, stats
            )
            translated[group_name] = wrapped[group_name]
        else:
            translated[group_name] = value

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(translated, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    return stats


def _default_path(rel: str) -> Path:
    return _REPO_ROOT / rel


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=_default_path("frontend/messages/en.json"),
        help="Path to the source (English) catalog. Default: frontend/messages/en.json.",
    )
    parser.add_argument(
        "--target",
        type=Path,
        default=_default_path("frontend/messages/it.json"),
        help="Path to write the translated catalog. Default: frontend/messages/it.json.",
    )
    parser.add_argument(
        "--locale",
        default="it",
        help="Target locale code, e.g. it / de / fr. Default: it.",
    )
    parser.add_argument(
        "--language",
        default="Italian",
        help="Human-readable target language name fed to the prompt. Default: Italian.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-translate even if the target already has the __translated_by__ marker.",
    )
    args = parser.parse_args(argv)

    print(f"translating {args.source} -> {args.target} ({args.locale}/{args.language})")
    started = time.perf_counter()
    stats = translate_catalog(
        source=args.source.resolve() if not args.source.is_absolute() else args.source,
        target=args.target.resolve() if not args.target.is_absolute() else args.target,
        locale=args.locale,
        language=args.language,
        force=args.force,
    )
    elapsed = time.perf_counter() - started

    print(
        f"done: {stats.translated} keys translated, "
        f"{stats.skipped_placeholder} skipped (placeholder mismatch), "
        f"{stats.llm_calls} LLM calls, {elapsed:.1f}s elapsed."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
