"""In-memory moderation queue for low-confidence extracted candidates.

CLAUDE.md: low-confidence extractions go to the moderation queue for human review (a
future review dashboard, e.g. Retool). This module is a deliberately tiny **stub**: a
process-local list with no persistence. It exists so the extraction pipeline has a real
place to enqueue ``needs_review`` candidates today; swap the storage for a durable queue +
dashboard later without changing callers.

Not thread-safe and not durable across restarts — intentional for the MVP stub.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # avoid an import cycle (extractor imports this module).
    from eva_api.research.extractor import CandidateEvent

# Module-level queue. Each candidate keeps its source link + raw snapshot so a reviewer
# can verify the extraction and re-parse if the source layout changed.
_QUEUE: list[CandidateEvent] = []


def enqueue(candidate: CandidateEvent) -> None:
    """Add a candidate to the moderation queue (pending human review)."""
    _QUEUE.append(candidate)


def pending() -> list[CandidateEvent]:
    """Return a shallow copy of the candidates awaiting review."""
    return list(_QUEUE)


def clear() -> None:
    """Empty the queue. Primarily for tests and dashboard 'resolve all' actions."""
    _QUEUE.clear()
