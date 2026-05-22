"""Emit the shared Event/Venue JSON Schema from the canonical Pydantic models.

Pydantic stays the single source of truth (CLAUDE.md); this script generates the
language-neutral contract that the frontend codes against. Run after changing any model:

    uv run python scripts/export_contracts.py

Writes to ``../packages/contracts/``.
"""

from __future__ import annotations

import json
from pathlib import Path

from eva_api.models import Event, VenueProfile

OUT_DIR = Path(__file__).resolve().parents[2] / "packages" / "contracts"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    contracts = {
        "event.schema.json": Event.model_json_schema(),
        "venue_profile.schema.json": VenueProfile.model_json_schema(),
    }
    for filename, schema in contracts.items():
        path = OUT_DIR / filename
        path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(OUT_DIR.parents[1])}")


if __name__ == "__main__":
    main()
