"""SQLAlchemy-backed place-card store — pre-warmed cache for ``/places``.

Place cards are expensive to generate (LLM summary + Wikimedia/Unsplash image lookup +
1–3 third-party signal gatherers). The user requirement is that opening the app shows
cards INSTANTLY — no on-demand work. So we persist whole cards generated ahead of time
by ``scripts/prewarm.py`` and the ``/places`` endpoint reads them straight back.

Mirrors :class:`~eva_api.store.sql_store.SqlEventStore`:

* One ``place_cards`` table, portable JSON column for the full card payload, indexed
  ``city_id`` for fast list-by-city queries.
* SQLite + Postgres "just work" from the same code (``JSONB`` on PG, ``JSON`` on SQLite).
* ``ensure_schema`` autocreates the table — fresh DB needs no manual SQL.
* Failures normalise to :class:`~eva_api.store.event_store.StoreError`.

Card invariants are re-enforced on read (CLAUDE.md): every row that fails Pydantic
validation (e.g. lost its ``sources`` somehow) is logged + skipped, so a malformed row
cannot leak through as a sourceless card.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Index,
    MetaData,
    String,
    Table,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine

from eva_api.models.place_card import PlaceCard
from eva_api.store.event_store import StoreError
from eva_api.store.sql_store import _engine_url

logger = logging.getLogger(__name__)

_PortableJSON = JSON().with_variant(JSONB, "postgresql")

# Separate MetaData from the events table so create_all here only touches our table —
# avoids surprise creation of the events schema in tests that only need place_cards.
_metadata = MetaData()

_place_cards_table = Table(
    "place_cards",
    _metadata,
    Column("id", String, primary_key=True),
    # Lower-cased city id (e.g. "lugano"). Indexed because list-by-city is the hot path.
    Column("city_id", String, nullable=False),
    Column("venue_id", String, nullable=False),
    # Full PlaceCard payload (Pydantic JSON-mode dump). Single column keeps schema simple
    # — the card model itself is the contract, not the table.
    Column("payload", _PortableJSON, nullable=False),
    Column(
        "stored_at",
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    ),
    Index("ix_place_cards_city_id", "city_id"),
)


def _card_city_id(card: PlaceCard) -> str:
    """Derive the city id we key on from the card's venue.

    Venue stores the display name (``"Lugano"``); we lowercase it so reads/writes are
    insensitive to the caller's casing. When a card has no city we fall back to ``""``
    so it doesn't crash the row but is also never returned by a city-scoped read.
    """
    return (card.venue.city or "").strip().lower()


class SqlPlaceCardStore:
    """Read/write persisted :class:`PlaceCard`s in a SQLAlchemy-managed table.

    Prefer :func:`get_place_card_store`, which builds this from settings and returns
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
        self._url = _engine_url(backend=backend, sqlite_path=sqlite_path, database_url=database_url)
        self._engine: Engine | None = None
        self._schema_ready = False

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            connect_args: dict[str, Any] = {}
            if self._backend == "postgres":
                connect_args["connect_timeout"] = 3
            try:
                from sqlalchemy import create_engine

                self._engine = create_engine(self._url, connect_args=connect_args, future=True)
            except Exception as exc:  # noqa: BLE001 — normalize engine-construction errors.
                logger.exception("place card store: engine construction failed")
                raise StoreError(f"engine construction failed: {exc}") from exc
        return self._engine

    def ensure_schema(self) -> None:
        """Create the ``place_cards`` table if it doesn't exist."""
        if self._schema_ready:
            return
        try:
            _metadata.create_all(self.engine)
        except Exception as exc:  # noqa: BLE001 — normalize any DB error.
            logger.exception("place card store: ensure_schema failed")
            raise StoreError(f"ensure_schema failed: {exc}") from exc
        self._schema_ready = True

    def upsert_cards(self, cards: Iterable[PlaceCard]) -> int:
        """Upsert place cards keyed on ``id``. Idempotent: re-running overwrites in place.

        We key by card ``id`` (a UUID generated when the card is built), not venue id —
        prewarm regenerates the whole card, so its id is fresh each run. Callers that
        want one-card-per-venue should delete the old card for that venue first; we
        keep the room here for future per-venue history.
        """
        cards_list = list(cards)
        if not cards_list:
            return 0
        self.ensure_schema()
        try:
            with self.engine.begin() as conn:
                for card in cards_list:
                    row = {
                        "id": str(card.id),
                        "city_id": _card_city_id(card),
                        "venue_id": str(card.venue_id),
                        "payload": card.model_dump(mode="json"),
                        "stored_at": datetime.now(UTC),
                    }
                    exists = conn.execute(
                        select(_place_cards_table.c.id).where(_place_cards_table.c.id == row["id"])
                    ).first()
                    if exists is None:
                        conn.execute(_place_cards_table.insert().values(**row))
                    else:
                        update_values = {k: v for k, v in row.items() if k != "id"}
                        conn.execute(
                            _place_cards_table.update()
                            .where(_place_cards_table.c.id == row["id"])
                            .values(**update_values)
                        )
        except StoreError:
            raise
        except Exception as exc:  # noqa: BLE001 — normalize any DB error.
            logger.exception("place card store: upsert failed")
            raise StoreError(f"upsert failed: {exc}") from exc
        logger.info("place card store: upserted %d card(s)", len(cards_list))
        return len(cards_list)

    def replace_city_cards(self, city_id: str, cards: Iterable[PlaceCard]) -> int:
        """Atomically replace all stored cards for ``city_id`` with the given set.

        prewarm uses this to keep the store at ``len(cards) per city`` rather than
        accumulating one extra row per run. ``city_id`` is lower-cased and used for
        BOTH the DELETE and the INSERT — using ``_card_city_id`` (derived from
        ``card.venue.city``) for the insert would silently store a card under a
        different key than the one we just deleted, leaving the slate unreachable
        when the venue's city field is missing or mis-cased.
        """
        cards_list = list(cards)
        normalized = (city_id or "").strip().lower()
        self.ensure_schema()
        try:
            with self.engine.begin() as conn:
                conn.execute(
                    _place_cards_table.delete().where(_place_cards_table.c.city_id == normalized)
                )
                if cards_list:
                    conn.execute(
                        _place_cards_table.insert(),
                        [
                            {
                                "id": str(card.id),
                                "city_id": normalized,
                                "venue_id": str(card.venue_id),
                                "payload": card.model_dump(mode="json"),
                                "stored_at": datetime.now(UTC),
                            }
                            for card in cards_list
                        ],
                    )
        except Exception as exc:  # noqa: BLE001 — normalize any DB error.
            logger.exception("place card store: replace_city_cards failed")
            raise StoreError(f"replace_city_cards failed: {exc}") from exc
        logger.info("place card store: replaced %s with %d card(s)", normalized, len(cards_list))
        return len(cards_list)

    def list_for_city(self, city_id: str) -> list[PlaceCard]:
        """Return persisted cards for ``city_id`` (lower-cased match)."""
        self.ensure_schema()
        normalized = (city_id or "").strip().lower()
        try:
            with self.engine.connect() as conn:
                result = conn.execute(
                    select(_place_cards_table)
                    .where(_place_cards_table.c.city_id == normalized)
                    .order_by(_place_cards_table.c.stored_at)
                )
                rows = [dict(r._mapping) for r in result]
        except Exception as exc:  # noqa: BLE001 — normalize any DB error.
            logger.exception("place card store: list_for_city failed")
            raise StoreError(f"list_for_city failed: {exc}") from exc

        cards: list[PlaceCard] = []
        for row in rows:
            payload = row.get("payload")
            if not isinstance(payload, dict):
                logger.warning("place card store: skipping row %s (bad payload)", row.get("id"))
                continue
            try:
                cards.append(PlaceCard.model_validate(payload))
            except Exception as exc:  # noqa: BLE001 — one bad row must not lose the rest.
                logger.warning(
                    "place card store: skipping unparseable row %s: %s", row.get("id"), exc
                )
        logger.info("place card store: %d card(s) read for city=%s", len(cards), normalized)
        return cards


def get_place_card_store(settings: Any) -> SqlPlaceCardStore | None:
    """Build a :class:`SqlPlaceCardStore` from settings, or ``None`` when unconfigured.

    Only the SQL backends (sqlite/postgres) are supported here — Supabase persistence
    for cards is out of scope (CLAUDE.md ships SQLite as the open-source default; the
    Supabase event store stays events-only for now). Returning ``None`` lets callers
    degrade gracefully (``/places`` falls back to on-demand generation).
    """
    backend = settings.store_backend

    if backend == "sqlite":
        return SqlPlaceCardStore(backend="sqlite", sqlite_path=settings.sqlite_path)

    if backend == "postgres":
        if not settings.database_url:
            logger.info("place card store: store_backend=postgres but DATABASE_URL unset; disabled")
            return None
        return SqlPlaceCardStore(backend="postgres", database_url=settings.database_url)

    return None
