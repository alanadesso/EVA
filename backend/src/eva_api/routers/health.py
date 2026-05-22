"""Liveness/health endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from eva_api.settings import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    """Basic liveness check; also surfaces the active environment."""
    settings = get_settings()
    return {"status": "ok", "environment": settings.environment}
