"""Observability: structured logging, request-ID propagation, and Sentry.

All wiring is guarded so the app runs with zero observability config (CLAUDE.md:
integration keys ship blank until wired). Logging is always on; Sentry is a no-op
without a DSN. Request IDs flow through structlog contextvars so every log line in a
request shares the same id, and the id is echoed on the response for client tracing.
"""

from __future__ import annotations

import logging
import uuid

import sentry_sdk
import structlog
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.types import ASGIApp

from eva_api.settings import Settings

REQUEST_ID_HEADER = "X-Request-ID"

_logging_configured = False

logger = structlog.get_logger(__name__)


def configure_logging(settings: Settings) -> None:
    """Configure structlog. JSON in non-development, console renderer otherwise.

    Idempotent: safe to call more than once (only the first call wires processors).
    """
    global _logging_configured
    if _logging_configured:
        return

    renderer: structlog.types.Processor = (
        structlog.dev.ConsoleRenderer()
        if settings.environment == "development"
        else structlog.processors.JSONRenderer()
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(settings.log_level.upper())
        ),
        cache_logger_on_first_use=True,
    )
    _logging_configured = True


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Attach a request id to every request.

    Reads an inbound ``X-Request-ID`` (so a client/proxy id is preserved) or mints a
    uuid4. Binds it into structlog contextvars for the duration of the request so all
    log lines share it, and echoes it back on the response header.
    """

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):  # noqa: ANN001, ANN201
        request_id = request.headers.get(REQUEST_ID_HEADER) or str(uuid.uuid4())
        structlog.contextvars.bind_contextvars(request_id=request_id)
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.unbind_contextvars("request_id")
        response.headers[REQUEST_ID_HEADER] = request_id
        return response


def init_sentry(settings: Settings) -> None:
    """Initialise Sentry when a DSN is configured; otherwise a no-op.

    Without a DSN this logs once at debug and returns, so local/test runs never touch
    the network.
    """
    if not settings.sentry_dsn:
        logger.debug("sentry_disabled", reason="no dsn configured")
        return

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        environment=settings.environment,
        integrations=[StarletteIntegration(), FastApiIntegration()],
    )
