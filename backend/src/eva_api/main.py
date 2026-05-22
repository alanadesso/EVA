"""FastAPI application factory for the EVA API."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from eva_api.routers import health, shortlist
from eva_api.settings import get_settings


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(title="EVA API")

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
    return app


app = create_app()
