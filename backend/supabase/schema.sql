-- EVA — Supabase events table (the served store).
--
-- Run this in the Supabase SQL editor (or `supabase db` migration) to create the table
-- that scripts/ingest.py writes to and /shortlist reads from. The row shape mirrors the
-- canonical `Event` Pydantic model (eva_api/models/event.py): scalar columns for the
-- top-level fields plus JSONB for the nested `venue` and `sources`.
--
-- Invariants carried over from the model:
--   * `id` is the canonical event UUID (dedup key) — upsert on conflict.
--   * `sources` must hold at least one source link (never-invent-an-event); enforced in
--     the application layer on read (Event validation rejects a sourceless row).
--   * times are stored in UTC (timestamptz).

create table if not exists events (
    id                     uuid        primary key,
    title                  text        not null,
    description            text,
    category               text        not null,
    starts_at              timestamptz not null,
    ends_at                timestamptz,
    status                 text        not null default 'scheduled',
    image_url              text,
    image_is_ai_generated  boolean     not null default false,
    venue                  jsonb       not null,
    sources                jsonb       not null,
    -- Bookkeeping: when this row was last written by an ingest pass.
    ingested_at            timestamptz not null default now()
);

-- The active-index read filters on end/start >= now and orders by start; index both.
create index if not exists events_starts_at_idx on events (starts_at);
create index if not exists events_ends_at_idx   on events (ends_at);
