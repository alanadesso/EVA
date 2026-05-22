"""Query parsing seam — turn free text into a typed :class:`EventQuery`.

The AI **parses** a user's free-text request into a structured, validated query (it never
invents events). A deterministic keyword heuristic is the fallback whenever no LLM is
configured or the call errors, so parsing is always available and never raises.
"""

from eva_api.query.parser import parse_query

__all__ = ["parse_query"]
