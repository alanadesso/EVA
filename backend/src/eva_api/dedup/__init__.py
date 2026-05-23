"""Deduplication module — collapse multi-source events into one canonical record.

CLAUDE.md: the same event can arrive from several sources (Ticketmaster + Eventfrog +
research scraper). The canonical-event invariant requires ONE record per real event, with
every source preserved in its ``sources[]`` list so the never-invent / source-link
guarantee holds while the index stays lean.

This package exposes :func:`dedupe` — pure (no I/O), deterministic, and safe to call on
any list of validated :class:`Event` instances.
"""

from __future__ import annotations

from eva_api.dedup.dedupe import dedupe

__all__ = ["dedupe"]
