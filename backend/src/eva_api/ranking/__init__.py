"""Ranking seam — narrow and order the aggregated index against a user's query.

Per CLAUDE.md the AI *narrows and ranks* but never decides and never invents: this layer
only reorders real events that are already in the index. The default ranker is **cheap,
pure, and deterministic** (no I/O, no LLM); an optional LLM re-rank is left as a clearly
marked, off-by-default seam.
"""

from eva_api.ranking.ranker import rank_events

__all__ = ["rank_events"]
