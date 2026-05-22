"""Abstract source-adapter contract.

Every aggregation source (Ticketmaster, Eventfrog, organizer push, research agent, ...)
implements this interface and validates its raw payload into canonical ``Event`` records.
Adapters *extract, never fabricate* (CLAUDE.md): a returned event always carries at least
one ``EventSource`` linking back to where the facts came from.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from eva_api.models import Event


class SourceAdapter(ABC):
    """Base class for a single aggregation source."""

    #: Stable, lowercase identifier for the source (also used as ``EventSource.name``).
    name: str

    @abstractmethod
    async def fetch(
        self,
        *,
        latitude: float,
        longitude: float,
        radius_km: int,
        window_days: int,
    ) -> list[Event]:
        """Fetch and normalize events near a point within a forward time window.

        Implementations must never raise on a single malformed upstream record — skip and
        continue so one bad event cannot take down the whole aggregation.
        """
        raise NotImplementedError
