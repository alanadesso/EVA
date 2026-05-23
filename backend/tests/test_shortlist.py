"""Shortlist endpoint tests (seed path, offline)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from eva_api.settings import get_settings


@pytest.fixture
def force_seed_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force the seed fallback: disable the store (no DB file touched) and pretend no
    source adapter is configured. The non-search live gate now checks ``active_adapters``
    (any configured source — Eventfrog / PredictHQ / etc., not just Ticketmaster), so
    we stub that to empty rather than enumerating every individual credential."""
    settings = get_settings()
    monkeypatch.setattr(settings, "store_backend", "none")
    monkeypatch.setattr("eva_api.routers.shortlist.active_adapters", lambda _s: [])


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
