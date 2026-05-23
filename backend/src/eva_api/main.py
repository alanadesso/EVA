"""FastAPI application factory for the EVA API."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from eva_api.observability import (
    RequestIDMiddleware,
    configure_logging,
    init_sentry,
)
from eva_api.routers import health, places, shortlist
from eva_api.settings import get_settings


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()

    # Observability first so construction-time and request logs are structured, and so
    # Sentry captures errors raised during the rest of setup. Both are guarded no-ops
    # when unconfigured.
    configure_logging(settings)
    init_sentry(settings)

    app = FastAPI(title="EVA API")

    # Tag every request with an id (inbound X-Request-ID or a fresh uuid4) for tracing.
    app.add_middleware(RequestIDMiddleware)

    # The wrapped/static-export frontend calls the API cross-origin (CLAUDE.md), so allow
    # the configured frontend origin explicitly.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(shortlist.router)
    app.include_router(places.router)
    return app


app = create_app()
