"""Concrete :class:`~eva_api.research.sources.WebSearchProvider` implementations.

Real web-search backends live here. They must return public, attributable
:class:`~eva_api.research.sources.Signal` snippets and never fabricate text — when a
backend is unavailable or errors, they degrade to ``[]`` (see ``sources`` module rules).
"""

from __future__ import annotations

from eva_api.research.providers.tavily import (
    TavilyWebSearchProvider,
    get_web_search_provider,
)

__all__ = ["TavilyWebSearchProvider", "get_web_search_provider"]
