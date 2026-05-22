"""Curated public Lugano event/program pages for the web-research source adapter.

These are PUBLIC listing/agenda pages (CLAUDE.md "Data sources" → structured scraping
targets). The research adapter fetches them through the LLM extraction agent, which
**extracts, never fabricates** and source-links every event back to the page it came from.

Usage policy (CLAUDE.md guardrails):
- Used **with attribution** — every emitted event keeps its source URL.
- We **honor delete-on-request** from any of these sources (propagated into the archive).
- Fetching respects ``robots.txt``, is rate-limited, and is heavily cached.
- These are public event *listings* only — NOT social feeds (IG/FB are authorized-only and
  never scraped) and not biometric/personal data.

Curate by hand for the launch city (Lugano); extend per new launch city.
"""

from __future__ import annotations

# Public Lugano agenda / program listing pages.
LUGANO_SOURCE_URLS: list[str] = [
    # City of Lugano official events agenda.
    "https://www.luganoeventi.ch/en/events",
    # Lugano Region (regional tourism board) events listing.
    "https://www.luganoregion.com/en/events",
    # Ticino cantonal tourism agenda.
    "https://www.ticino.ch/en/events.html",
    # LAC Lugano Arte e Cultura — flagship arts/theatre/music venue programme.
    "https://www.luganolac.ch/en/calendar",
    # MASI Lugano (Museo d'arte della Svizzera italiana) — exhibitions/events.
    "https://www.masilugano.ch/en/whats-on",
]
