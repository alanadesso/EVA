# EVA — Lugano Event Aggregator

A preference-aware event aggregator: it aggregates events scattered across many sources
into one index, lets the AI **narrow and rank** to a user's preferences, and lets the
**user pick** events (swipe/select) to build a personal agenda. Lugano first, built to
scale. See [`CLAUDE.md`](./CLAUDE.md) for the full spec and invariants, and
[`Lugano_Event_Aggregator_Research.md`](./Lugano_Event_Aggregator_Research.md) for the
business case.

## Repository layout

```
backend/            FastAPI + Pydantic API, managed with uv
frontend/           Next.js 16 (App Router) web client, static-export ready for Capacitor
packages/contracts/ Shared Event/VenueProfile JSON Schema (generated from the Pydantic models)
docker-compose.yml  PostGIS + Redis (not needed for the current walking skeleton)
```

## What runs today (walking skeleton)

One end-to-end slice: the backend `/shortlist` endpoint serves source-linked canonical
events (live from the Ticketmaster Discovery adapter when a key is set, otherwise a
cold-start Lugano seed), and the frontend renders them in a swipe deck. Also scaffolded:
the source-adapter abstraction, the ai-hub LLM boundary, and the public-data
venue-profiling research seam.

## Run it

**Backend** (from `backend/`):

```bash
uv sync                                            # install deps into .venv
uv run uvicorn eva_api.main:app --reload --port 8000
curl localhost:8000/health
curl localhost:8000/shortlist

uv run pytest                                      # all tests (offline)
uv run pytest tests/test_shortlist.py              # a single test file
uv run ruff check . && uv run ruff format .        # lint + format
uv run python scripts/export_contracts.py          # regenerate the shared JSON schema
```

**Frontend** (from `frontend/`):

```bash
npm install
npm run dev                                        # http://localhost:3000 → /en/deck
npm run build                                      # static ./out (Capacitor-ready)
npm run lint
```

The frontend reads the API base from `NEXT_PUBLIC_API_URL` (default
`http://localhost:8000`) and falls back to a local mock if the API is unreachable, so the
deck renders even with the backend down.

## Configuration

Copy `.env.example` to `.env` and fill in credentials. All keys are optional — each
integration degrades gracefully when its key is absent (e.g. `/shortlist` serves the seed
without a Ticketmaster key; the venue profiler skips sources it has no credentials for).
`.env` is gitignored.

## Conventions

Python via **uv**; **Pydantic** models at every boundary; all LLM calls route through the
**ai-hub** layer (`backend/src/eva_api/aihub.py`); frontend strings are externalized for
i18n. Never invent an event — every event is source-linked back to its origin.
