"""AI place cards — the "IG-recreation" surface.

A :class:`~eva_api.models.place_card.PlaceCard` is built from PUBLIC mentions only
(Reddit, Google Maps, web search via the configured provider) plus a free image
(Wikimedia Commons primary, Unsplash optional fallback). It is a *characteristic, never
an event* — see ``eva_api.models.place_card`` for the structural enforcement of the rule.
"""

from eva_api.places.generator import generate_place_card

__all__ = ["generate_place_card"]
