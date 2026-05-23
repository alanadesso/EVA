"""SQLAlchemy-backed event store — the open-source served event index.

This is the default persistence path: a single ``events`` table reached through a
SQLAlchemy 2.x Engine. The SAME schema runs on two open-source backends, selected by
:class:`~eva_api.settings.Settings`:

* **SQLite** (``store_backend="sqlite"``) — a local file (``sqlite_path``). Zero setup:
  ``ensure_schema`` creates the table, so a fresh checkout just works.
* **Postgres** (``store_backend="postgres"``) — a server reached via ``database_url``
  (e.g. the docker-compose ``postgis`` service). A SHORT connect timeout makes a down DB
  fail fast so the caller can degrade gracefully instead of hanging.

It mirrors :class:`~eva_api.store.event_store.EventStore`: same
``upsert_events`` / ``list_active_events`` interface and the same two invariants across
the serialize/deserialize boundary:

* **Never invent an event / source-link everything** — a row only deserializes back into
  an ``Event`` if it carries at least one source; ``Event`` validation rejects a
  sourceless row, so a malformed row cannot surface as an event.
* **Times in UTC** — written and read as timezone-aware datetimes.

``venue`` and ``sources`` are stored as portable JSON (``JSONB`` on Postgres, ``JSON`` on
SQLite) so the one model works unchanged on both backends. DB / parse failures are wrapped
in :class:`~eva_api.store.event_store.StoreError`.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    create_engine,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine

from eva_api.models import Event
from eva_api.store.event_store import StoreError, _event_to_row, _row_to_event

logger = logging.getLogger(__name__)

# Portable JSON: JSONB on Postgres (indexable, typed), plain JSON elsewhere (SQLite). The
# SAME column definition works on both backends.
_PortableJSON = JSON().with_variant(JSONB, "postgresql")

_metadata = MetaData()

_events_table = Table(
    "events",
    _metadata,
    Column("id", String, primary_key=True),
    Column("title", String, nullable=False),
    Column("description", String, nullable=True),
    Column("category", String, nullable=False),
    Column("starts_at", DateTime(timezone=True), nullable=False),
    Column("ends_at", DateTime(timezone=True), nullable=True),
    Column("status", String, nullable=False),
    Column("image_url", String, nullable=True),
    Column("image_is_ai_generated", Boolean, nullable=False, default=False),
    Column("venue", _PortableJSON, nullable=False),
    Column("sources", _PortableJSON, nullable=False),
    Column(
        "ingested_at",
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    ),
)


def _parse_dt(value: Any) -> datetime | None:
    """Coerce a stored datetime back to an aware UTC datetime.

    SQLite hands back naive datetimes (or ISO strings); Postgres returns aware ones. We
    normalize everything to aware UTC so ``Event`` validation and the active filter agree.
    """
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _engine_url(*, backend: str, sqlite_path: str, database_url: str | None) -> str:
    if backend == "sqlite":
        # sqlite:///relative/path  or  sqlite:///:memory: handled by callers passing that path.
        if sqlite_path == ":memory:":
            return "sqlite:///:memory:"
        return f"sqlite:///{sqlite_path}"
    if backend == "postgres":
        if not database_url:
            raise StoreError("postgres store requires database_url")
        return database_url
    raise StoreError(f"unsupported sql backend: {backend!r}")


class SqlEventStore:
    """Read/write canonical events in a SQLAlchemy-managed ``events`` table.

    Works on SQLite and Postgres from the same model. Prefer
    :func:`~eva_api.store.get_event_store`, which builds this from settings and returns
    ``None`` when the selected backend is unconfigured.
    """

    def __init__(
        self,
        *,
        backend: str,
        sqlite_path: str = "eva.db",
        database_url: str | None = None,
    ) -> None:
        self._backend = backend
        self._url = _engine_url(
            backend=backend, sqlite_path=sqlite_path, database_url=database_url
        )
        self._engine: Engine | None = None
        self._schema_ready = False

    @property
    def engine(self) -> Engine:
        """The cached SQLAlchemy Engine (built lazily on first use)."""
        if self._engine is None:
            connect_args: dict[str, Any] = {}
            if self._backend == "postgres":
                # Fail fast when the DB is down so the caller can degrade gracefully
                # rather than blocking the request.
                connect_args["connect_timeout"] = 3
            try:
                self._engine = create_engine(self._url, connect_args=connect_args, future=True)
            except Exception as exc:  # noqa: BLE001 — normalize engine-construction errors.
                logger.exception("sql store: engine construction failed")
                raise StoreError(f"engine construction failed: {exc}") from exc
        return self._engine

    def ensure_schema(self) -> None:
        """Create the ``events`` table if it doesn't exist (dev needs no manual SQL)."""
        if self._schema_ready:
            return
        try:
            _metadata.create_all(self.engine)
        except Exception as exc:  # noqa: BLE001 — normalize any DB error.
            logger.exception("sql store: ensure_schema failed")
            raise StoreError(f"ensure_schema failed: {exc}") from exc
        self._schema_ready = True

    def upsert_events(self, events: list[Event]) -> int:
        """Upsert events into the store (keyed on ``id``); return the number written.

        Idempotent: re-ingesting the same canonical event overwrites its row rather than
        duplicating it. Dialect-agnostic select-then-insert/update. Returns 0 for empty.
        """
        if not events:
            return 0
        self.ensure_schema()
        try:
            with self.engine.begin() as conn:
                for event in events:
                    row = _event_to_row(event)
                    row["starts_at"] = _parse_dt(row["starts_at"])
                    row["ends_at"] = _parse_dt(row["ends_at"])
                    row["ingested_at"] = datetime.now(UTC)
                    exists = conn.execute(
                        select(_events_table.c.id).where(_events_table.c.id == row["id"])
                    ).first()
                    if exists is None:
                        conn.execute(_events_table.insert().values(**row))
                    else:
                        update_values = {k: v for k, v in row.items() if k != "id"}
                        conn.execute(
                            _events_table.update()
                            .where(_events_table.c.id == row["id"])
                            .values(**update_values)
                        )
        except StoreError:
            raise
        except Exception as exc:  # noqa: BLE001 — normalize any DB error.
            logger.exception("sql store: upsert failed")
            raise StoreError(f"upsert failed: {exc}") from exc
        logger.info("sql store: upserted %d event(s)", len(events))
        return len(events)

    def list_active_events(self) -> list[Event]:
        """Return active-index events: ``ends_at >= now`` OR (no end AND ``starts_at >= now``).

        Resolves "past" against UTC now, mirroring ``Event.is_active``. Unparseable rows
        are skipped (logged), so one bad row never loses the rest.
        """
        self.ensure_schema()
        now = datetime.now(UTC)
        try:
            with self.engine.connect() as conn:
                result = conn.execute(
                    select(_events_table)
                    .where(
                        or_(
                            _events_table.c.ends_at >= now,
                            (_events_table.c.ends_at.is_(None))
                            & (_events_table.c.starts_at >= now),
                        )
                    )
                    .order_by(_events_table.c.starts_at)
                )
                rows = [dict(r._mapping) for r in result]
        except Exception as exc:  # noqa: BLE001 — normalize any DB error.
            logger.exception("sql store: list_active_events query failed")
            raise StoreError(f"list_active_events failed: {exc}") from exc

        events: list[Event] = []
        for row in rows:
            try:
                # Datetimes may come back naive (SQLite) — normalize to aware UTC ISO so
                # Event validation accepts them.
                starts = _parse_dt(row.get("starts_at"))
                ends = _parse_dt(row.get("ends_at"))
                row["starts_at"] = starts.isoformat() if starts else None
                row["ends_at"] = ends.isoformat() if ends else None
                events.append(_row_to_event(row))
            except Exception as exc:  # noqa: BLE001 — one bad row must not lose the rest.
                logger.warning(
                    "sql store: skipping unparseable row %s: %s", row.get("id"), exc
                )
        logger.info("sql store: %d active event(s) read", len(events))
        return events
