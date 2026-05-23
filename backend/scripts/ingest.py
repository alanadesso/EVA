"""Compatibility alias for ``scripts/prewarm.py --events-only``.

Historically this script populated only the event store. The pre-warm pipeline
(``scripts/prewarm.py``) now also persists place cards + images, but the existing
events-only behaviour is still useful (cron jobs, tighter latency, callers that
don't want LLM cost on every refresh).

To avoid two divergent ingest paths, this thin entrypoint simply forwards to
``scripts/prewarm.py`` with ``--events-only`` injected, preserving the original CLI
surface (``--city``, ``--per-source``, ``--dummy-only``).
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the sibling ``prewarm`` module importable whether this script is launched
# directly (``uv run python scripts/ingest.py``) or via the package machinery.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from prewarm import main as _prewarm_main  # noqa: E402 — sys.path tweak above


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--events-only" not in args:
        args.append("--events-only")
    # Preserve the historical ingest default of ~5 events/source so existing cron
    # entries don't silently 10x their volume just because we delegated to prewarm
    # (whose own default is higher to make the bare `prewarm.py` produce a richer
    # one-shot store). Only inject when the caller hasn't picked a value.
    if "--per-source" not in args:
        args.extend(["--per-source", "5"])
    return _prewarm_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
