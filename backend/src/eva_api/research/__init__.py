"""Research / venue-profiling seam.

Builds **venue profiles** — summaries of *what a venue usually does* — from public,
aggregatable third-party signals (Google Maps category + reviews, official Reddit API,
press/blog web mentions). See CLAUDE.md "Venue profiling".

HARD LINE (enforced throughout this package): a venue profile is a *characteristic, never
an event*. It carries no date/time and must never be converted into a dated listing. Only
public data is used; social/biometric feeds are never scraped. All LLM summarisation
routes through ``eva_api.aihub``.
"""

from eva_api.research.venue_profiler import profile_venue

__all__ = ["profile_venue"]
