"""Observability tests (offline): request-id propagation, guarded Sentry, idempotent logging."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from eva_api.observability import (
    REQUEST_ID_HEADER,
    configure_logging,
    init_sentry,
)
from eva_api.settings import Settings


def test_health_response_has_request_id_header(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers.get(REQUEST_ID_HEADER)


def test_inbound_request_id_is_echoed(client: TestClient) -> None:
    inbound = "test-request-id-123"
    response = client.get("/health", headers={REQUEST_ID_HEADER: inbound})
    assert response.headers.get(REQUEST_ID_HEADER) == inbound


def test_generated_request_id_when_absent(client: TestClient) -> None:
    r1 = client.get("/health")
    r2 = client.get("/health")
    # Two requests with no inbound id get distinct, generated ids.
    assert r1.headers[REQUEST_ID_HEADER] != r2.headers[REQUEST_ID_HEADER]


def test_init_sentry_noop_without_dsn() -> None:
    settings = Settings(sentry_dsn=None)
    with patch("eva_api.observability.sentry_sdk.init") as mock_init:
        init_sentry(settings)  # must not raise
        mock_init.assert_not_called()


def test_init_sentry_inits_with_dsn() -> None:
    settings = Settings(sentry_dsn="https://example@o0.ingest.sentry.io/0")
    with patch("eva_api.observability.sentry_sdk.init") as mock_init:
        init_sentry(settings)
        mock_init.assert_called_once()
        kwargs = mock_init.call_args.kwargs
        assert kwargs["dsn"] == settings.sentry_dsn
        assert kwargs["environment"] == settings.environment
        assert kwargs["traces_sample_rate"] == settings.sentry_traces_sample_rate


def test_configure_logging_is_idempotent() -> None:
    settings = Settings(environment="development")
    configure_logging(settings)
    configure_logging(settings)  # second call must not raise
