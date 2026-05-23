"""Shortlist endpoint tests (seed path, offline)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from eva_api.settings import get_settings


@pytest.fixture
def force_seed_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force the seed fallback: disable the store (no DB file touched) and clear every
    Ticketmaster credential on the cached settings (the live gate resolves the consumer
    key first, then the legacy api key)."""
    settings = get_settings()
    monkeypatch.setattr(settings, "store_backend", "none")
    monkeypatch.setattr(settings, "ticketmaster_consumer_key", None)
    monkeypatch.setattr(settings, "ticketmaster_api_key", None)


def test_shortlist_seed_path(client: TestClient, force_seed_path: None) -> None:
    response = client.get("/shortlist")
    assert response.status_code == 200

    body = response.json()
    assert body["source"] == "seed"
    assert body["count"] > 0
    assert body["count"] == len(body["events"])

    # Never-invent-an-event / source-link invariant: every served event must carry at
    # least one source with a real URL.
    for event in body["events"]:
        assert event["sources"], "event must have at least one source"
        first = event["sources"][0]
        assert first["url"], "source must link back to its origin"
