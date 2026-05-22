# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Project context for AI-assisted development. Read this before writing or changing code.
(Business case, market, competitors, monetization, and roadmap live in the separate research document — this file is technical + features only.)

## What we're building

A **preference-aware event aggregator** (Lugano first, built to scale beyond). It aggregates events scattered across many sources into one index, lets the AI **narrow and rank** to a user's preferences, and lets the **user pick** events by swiping or selecting to build a **personal agenda**.

## Repository status (read first)

**Walking skeleton + tooling expansion in place.** Backend `/shortlist?q=...` parses a
free-text query (`query/parser.py`, ai-hub + heuristic fallback), aggregates across source
adapters, **ranks** to the query (`ranking/ranker.py`), and serves source-linked canonical
events (live Ticketmaster when keyed, else cold-start seed) → the Next.js swipe deck.

Source adapters (`adapters/`, all guarded on their key, register in `registry.py`):
**ticketmaster** (live; uses the *Consumer Key* via `settings.ticketmaster_key`),
**predicthq**, **eventfrog**, **songkick** (partner-gated), **bandsintown** (artist-scoped),
and **research** — a web-research adapter that LLM-extracts events from public Lugano pages
(`research/extractor.py` + `data/lugano_sources.py`), robots/rate-limit/cache-respecting,
low-confidence → `research/moderation.py`. All LLM calls go through `aihub.py`.
Venue profiling: `research/sources.py` (Reddit API + Google Maps), **Tavily** web search
(`research/providers/tavily.py`), and an **open-source** path — Nominatim geocoder
(`geocoding/nominatim.py`, no key) + OSM/Overpass signals (`research/osm.py`).
Observability: `observability.py` (structlog + `X-Request-ID` middleware + guarded Sentry);
frontend has client-only Sentry + PostHog (swipe analytics).

**Serving from a store (not live per request):** when Supabase is configured
(`SUPABASE_URL`/`SUPABASE_KEY`), `/shortlist` reads events from the Supabase `events` table
first (`store/event_store.py`; table = `backend/supabase/schema.sql`), falling back to
live aggregate → seed when unconfigured/empty/erroring. Populate the store on demand with
`scripts/ingest.py` (caps ~5/source + seed dummy; a cron will call it later — not wired
now). `scripts/ingest_research.py` is the separate Apify/LLM web-research ingest.

**Frontend is a multi-view app** (not just the deck): bottom-tab shell (`components/NavBar.tsx`)
over Home / **Browse** (filterable list, `lib/filter.ts`) / **Map** (OSM via Leaflet, client-only
dynamic import) / **Discover** (the swipe deck) / **Agenda** (saved events + `.ics` export,
`lib/ics.ts`) / **Settings** (interests, theme, location, data controls). Shared client state
(agenda / dismissed / preferences) is localStorage-backed in `lib/store/AppStateProvider.tsx`
(device-local; no accounts yet). Everything stays `output:'export'`-safe.

Layout: `backend/` (uv + FastAPI + Pydantic), `frontend/` (Next.js 16, static-export
ready for Capacitor), `packages/contracts/` (shared Event/VenueProfile JSON Schema,
**generated** from the Pydantic models — Pydantic stays the source of truth; regenerate
with `scripts/export_contracts.py` after changing a model). `docker-compose.yml`
(PostGIS + Redis) exists but is **not yet wired** — the slice runs infra-free.

**Commands** (also in `README.md`):
- Backend (from `backend/`): `uv sync`; `uv run uvicorn eva_api.main:app --reload --port 8000`;
  `uv run pytest` (all, offline) / `uv run pytest tests/test_shortlist.py` (single);
  `uv run ruff check .` + `uv run ruff format .`; `uv run python scripts/export_contracts.py`.
- Frontend (from `frontend/`): `npm install`; `npm run dev` (→ `/en/deck`);
  `npm run build` (static `./out`, **must stay green** — proves no server-only feature
  broke static export / Capacitor compatibility); `npm run lint`.

**Still unbuilt** (clean seams left for these): JS-rendering scrapers for SPA event sites
(the raw-HTTP research adapter can't crack luganoeventi/LAC — an Apify-backed scraper is
the next step), authorized IG/FB ingestion, dedup across sources (registry returns the raw
union; `aggregate` has the dedup TODO), DB/PostGIS persistence, Redis cache, auth, Stripe,
Capacitor wrap. Follow **Tech stack** + **Tooling & workflow
conventions** below; plan with **brainstorming**, build via **feature-dev**, fetch docs
via **context7**, route LLM calls through the **ai-hub** layer (`backend/src/eva_api/aihub.py`).

**Gotchas baked into the scaffold:** frontend is `output: 'export'` (no middleware/proxy,
no `/api` rewrites, `images.unoptimized` — i18n uses a `[locale]` segment, the API is
called cross-origin so the backend ships CORS); `pydantic-settings` reads the repo-root
`.env` via `../.env` relative to the `backend/` CWD; the canonical `Event` requires
`len(sources) >= 1` (sourceless events raise) and `VenueProfile` has **no date field** by
design (a profile can never become an event).

## Core principles (do not violate)

1. **Never invent an event.** Every event shown must come from the aggregated index and link back to its real source. The AI may parse queries, rank, and (later) arrange — it must never generate event facts.
2. **Aggregation is the product.** The AI narrows and ranks; it does not decide. The user is always the chooser.
3. **Prefilter, then aggregate.** Scope ingestion by geography (start: Lugano + radius) and relevance. Do not ingest a global firehose. Keep the index clean, cheap, and high-signal; let personalization narrow further at query time.
4. **Source-link everything.** Each event card carries its origin and a freshness timestamp. Handle cancelled / sold-out / postponed states explicitly.
5. **Start in English; multilanguage is a next step.** Ship the MVP **English-only**, but build **i18n-ready from day one** (externalized strings, no hard-coded copy) so IT (primary for Lugano), DE, and FR can be added later without a refactor. User-submitted content stays in its original language with optional machine translation.
6. **Never inflate metrics or fake users.** Phone/email verification, transparent reporting.
7. **Respect platform terms and privacy.** Prefer organizer-pushed content over scraping that breaches terms. Attribution + delete-on-request for scraped sources. No scraping of facial/biometric data.

## Architecture (pipeline)

```
prefilter (scope: region + categories)
   → aggregate (APIs → structured scraping → organizer push → moderated UGC)
   → normalize + deduplicate (one canonical event record)
   → rank against user preference profile + context (date window, location, time of day)
   → present shortlist  → user swipes/selects  → personal agenda
```

## Features

- **Personal agenda:** the user's saved selections — time-sorted, conflict-flagged, calendar-exportable (Google/Apple), shareable.
- **Independent category browse:** each category (Music, Theatre, Nightlife, Food & Wine, Sports, Art, Family, Civic, Festivals, Community, Conferences) is filterable on its own by date + location, alongside the AI shortlist.
- **Smart suggestions with no filter set:** show a curated shortlist from the learned preference profile; refine from swipe signals.
- **Swipe to triage (deck) / tap (list):** the discovery deck shows **only events passing the date/period/location/preference prefilter**. **Swipe right → add to agenda. Swipe left → dismiss** (hidden permanently for this user + recorded as a negative preference signal). The list/grid layout offers the same two actions (add / hide). Events that are added or dismissed never reappear in the shortlist. Provide **undo for the last swipe** (accidental dismissals).
- **Preference profile:** explicit interests + implicit signals — right-swipes (positive) and left-swipes/dismissals (negative) — feed ranking; dismissed events are suppressed per-user and similar events (category/venue/organizer/artist) are deprioritized.
- **Organizer submission & social connect:** dashboard for venues/organizers to push events directly, plus one-tap **"Connect your Instagram / Facebook page"** (OAuth) so the agent can read *their* authorized posts/events. Strongest pitch to small venues with no website: free discovery distribution the moment they connect.
- **AI flyer / event imagery:** for events lacking usable artwork (text-only, social-only, or agent-extracted listings), generate a visual flyer/card **from the real event record's fields**. The flyer is **presentational only** — every fact (title, date, venue, lineup, price) comes from the record and stays source-linked; the image never introduces unverified details. **Label it AI-generated** and distinguish it from an official poster. Avoid copyrighted artwork and misleading depictions of real identifiable people; run generated images through the existing image-moderation step; route generation through the `ai-hub` skills.
- **"Check this place" suggestions:** for venues matching a user's tastes, surface the **venue** (from its profile) with its own links — distinct from event cards, clearly labelled, never a fabricated event.
- **Notifications:** follow-organizer / follow-category / "near you" alerts (native push once wrapped).
- **Monetization hooks to build in:** affiliate "Get tickets" links per event/agenda item (Ticketcorner / Eventfrog / Eventbrite / Ticketmaster); labelled sponsored/boosted slots in the shortlist; subscription gating for premium features; B2B organizer analytics; white-label/embeddable instance. (Pricing and strategy: see research doc.)

## Data sources (aggregation targets)

APIs first: **Eventfrog** (largest Swiss calendar; primary partnership target), **Ticketmaster Discovery** (free tier ~5,000 calls/day), **Bandsintown**, **Songkick**. Optionally **PredictHQ** for cold-start density/dedup.

Then structured scraping (with attribution + delete-on-request): luganoeventi.ch / agendalugano.ch, luganoregion.com, ticino.ch, tio.ch/agenda, laregione.ch/agenda, luganolac.ch (LAC), MASI, Petzi venues.

Then **organizer push** (free dashboard so venues send events directly) and **moderated user submissions**.

### Venue registry (foundational asset)

A curated table of venues — bars, clubs, concert halls, theatres, lounges — each with: name, type, **geocoded Google Places `place_id` + coordinates**, and any social handles (IG/FB) and website. This is what makes "identify the location of an event" trivial: an event tied to a venue **inherits the venue's coordinates** — no need to parse a location out of free text. The registry is also the canonical venue key for dedup. Seed it by hand for the launch city.

### Social platforms (Instagram / Facebook) — authorized-only

Many long-tail venues have **no website**; their IG or FB page *is* their program. But as of 2026 you **cannot legitimately read an arbitrary venue's social feed**: Instagram's Basic Display API was shut down (Dec 2024) and the Graph API only reads accounts that authorized your app; Facebook's Page **Events** edge is a restricted endpoint and reading a Page's events requires a Page token granted by a manager. So:

- **Connect track (compliant, primary):** the organizer dashboard offers one-tap **"Connect your Instagram / Facebook page"** (OAuth, Business/Creator account). Once connected, read *that venue's* posts/events via Graph API → research agent parses into candidate events → moderation. **Prefer Facebook events when available** — they carry structured date/time/location fields, unlike IG captions which must be parsed. Use IG for the social-only content FB misses.
- **Cold-start track (bridge, before a venue connects):** **manual/community curation** — a human reads the venue's public page and records the *facts* (date, time, venue, lineup — not copyrightable), links back to the source, and uses venue-provided or AI-generated imagery (never lifts their photos). Doesn't scale; seeds the city until the connect flywheel turns.
- **Hard line:** never automate reading of social feeds the venue hasn't authorized (ToS violation, both platforms). No scraping of IG/FB feeds.
- **Embedding:** Meta **oEmbed Read** may be used to display an individual public post as an event's media/attribution — display only, not a discovery/data source.

### Venue profiling (public third-party sources — no scraping)

Build a **venue profile** summarizing *what a venue usually does* from public, aggregatable sources (Google Maps category + reviews, Reddit, TripAdvisor, press/blog mentions, and listings where the venue already appears). Stores tags like genre, typical categories, busy days, vibe. Two uses: (1) **recommend the venue itself** — a clearly-labelled "you might want to check this place" suggestion to users whose tastes match, with the venue's own links; (2) **priors for parsing/ranking** (a known jazz bar's posts are likelier jazz events). **Hard limit:** a profile is a *characteristic, never an event* — never convert it into a dated listing that wasn't sourced from a real event (preserves the never-invent-an-event principle). Profile generation uses public data only; route any LLM summarization through `ai-hub`.

### Research/extraction agent (long-tail venues)

For venues with a public **program page** (website) but no API/scraper, an AI agent navigates the page, extracts events, and validates them into the canonical model. The same agent parses posts from **authorized** IG/FB connections. It **extracts, never fabricates** — low-confidence extractions go to the moderation queue, every extracted event keeps its source URL, and the **raw fetched page/post snapshot is stored alongside the candidate** so a reviewer can verify and re-parse if layout changes. Respect robots.txt / ToS, rate-limit, cache. Route LLM calls through the `ai-hub` skills. Long-tail only — fixed adapters/APIs are cheaper and more reliable at volume.

Each source adapter validates into the Pydantic canonical-event model.

## Deduplication (critical)

The same event may arrive from several sources and must collapse to one canonical record.
- **Blocking:** same city + (same date OR venue within radius).
- **Fuzzy match:** title (edit-distance / Jaro-Winkler), venue (token-based + geocode), performers, date/time window.
- **Canonical venue key:** geocoded Google Places place_id.
- **On UGC submission:** if a likely duplicate is found, prompt "is this the same as X? edit instead" rather than creating a new record.

## Event lifecycle & retention

- **Active index = future + ongoing events only.** Only events whose end (or start, if no end) is now-or-later are served to users and considered in shortlists. Keeps the served index lean (see the *prefilter* principle).
- **Expiry job:** a scheduled job moves events past their end time out of the active index. Store all times in **UTC**; resolve "past" against the venue's local timezone (Lugano = `Europe/Zurich`); for events with no end time, treat as expired at end of the start day (configurable buffer).
- **Archive, don't immediately delete.** Move expired events to an **archive** table/store rather than deleting, because: (a) dedup needs history to avoid re-ingesting the same past event as "new"; (b) agenda items, dismissals, and swipe signals reference event records — don't break those FKs; (c) attribution/analytics and recommender training rely on past events.
- **Hard-delete only after a retention window** and only once no longer referenced. Always honor **source delete-on-request** and **user data-deletion requests**, propagating deletion into the archive too.

## Spam / moderation (for UGC)

Verified organizer profiles (email + phone) → per-organizer trust score → low-trust = pre-publication human review → crowd flagging with auto-unpublish at N reports → image moderation (perceptual hash + moderation API) → anti-bot (verification, device fingerprinting, behavioural checks).

## Tech stack

- **Backend:** **Python**, managed with the **`uv`** package manager (use `uv` for all dependency, venv, and run operations — not pip/poetry/conda). FastAPI for the API layer.
- **Models & validation:** use **Pydantic** wherever possible — request/response schemas, the canonical event record, ingestion source adapters, config, and LLM input/output contracts. Prefer Pydantic models over loose dicts.
- **Frontend / client strategy:** **Next.js 16** (App Router), **English-only at launch but i18n-scaffolded** (Next.js i18n routing + externalized message catalogs) so IT/DE/FR can be added later without refactor. **Web-first, then wrap — do not build a separate native app in parallel.** Path: (1) mobile-first responsive web app (optionally a **PWA** for cheap installability + offline) for MVP; (2) wrap the same codebase in **Capacitor** for App Store / Play Store with reliable native push, geolocation, and calendar access, reusing the vast majority of the web code; (3) true native (Expo/React Native) only later, and only if a wall appears the wrapper can't clear (heavy animation / deep native integration) — unlikely for this product. **SSR caveat:** Next.js is SSR-oriented while Capacitor serves static assets on-device, so the wrapped build must run Next in static-export/SPA mode (or point the shell at the hosted PWA); plan this split early.
- **Data:** PostgreSQL + PostGIS (geo) + Redis (feed cache). Vector embeddings of event descriptions for semantic retrieval.
- **Search/rank:** Typesense or Elasticsearch; start with content-based ranking (categories + venue + organizer history), upgrade to collaborative filtering past ~10k users.
- **Ingestion:** scheduled jobs (Airflow/Dagster) per source; dedup via a record-linkage library; Google Places place_id as canonical venue key.
- **Moderation:** moderation API + image hashing + a human-review dashboard (e.g. Retool).
- **Auth:** email + phone; Apple/Google SSO. **Payments:** Stripe.
- **Analytics:** PostHog or Amplitude; Sentry for errors.

> Keep per-query LLM cost low: use cheap models for ranking, cache aggressively, reserve any generative step.

## Design direction (UI): bold & expressive

Modern, high-energy, photo-forward, **mobile-first**. Bold ≠ chaotic — keep it disciplined via a tight token set; no ad-hoc one-off values.

- **Type:** large, confident display type as a hero element (event titles set big). Strong display/grotesk for headlines (variable fonts, e.g. Clash Display / Space Grotesk / General Sans), clean neutral sans for body. Decisive type scale, tight leading on headlines. Load via `next/font`.
- **Color:** high-contrast base (near-black or crisp off-white) + **1–2 electric accents** used decisively (e.g. electric violet/blue + an acid highlight). Define a full token scale: bg, surface, text, muted, accent, accent-foreground, plus semantic **like/success** and **dismiss/danger**. Support **light + dark** (system default). Hold **WCAG AA** contrast despite the vivid accents.
- **Category color-coding:** each event category gets a signature accent — but **never rely on color alone**; always pair with a label + icon.
- **Layout:** edge-to-edge imagery, big rounded cards (single radius token), a punchy spacing scale, occasional dynamic/asymmetric composition over rigid grids, large tap targets.
- **Imagery:** event photography is the hero; bold gradient/scrim overlays for text legibility; AI flyers fill gaps (always labelled).
- **Motion (core to the energy):** spring physics on the swipe deck, satisfying fling/snap, micro-interactions + **haptics** on like/dismiss, smooth page transitions. Centralize durations/easings as tokens. **Respect `prefers-reduced-motion`.**
- **Components:** chunky pill buttons, bold category chips, strong visible focus states. shadcn/ui is fine as a headless base **but heavily restyled** to these tokens — not the default shadcn look.
- **Implementation:** all of the above live as **CSS variables / Tailwind theme tokens** (color scale, type scale, spacing, radius, elevation, motion). Components consume tokens, never literals.

## Tooling & workflow conventions (required — don't improvise equivalents)

- **LLM calls → use the `ai-hub` skills.** Any LLM call (query parsing, ranking assistance, optional agenda arrangement, translation) goes through the relevant `ai-hub` skill / `.md`, not hand-rolled provider calls. Keep all LLM interaction behind that layer so models, prompts, and cost controls stay centralized.
- **Up-to-date references → use `context7`.** Pull current docs/API references for any library or framework (Next.js 16, FastAPI, Pydantic, `uv`, PostGIS, etc.) via **context7** rather than relying on memory.
- **Development → use the `feature-dev` plugin.** Run feature implementation through the **feature-dev** workflow.
- **Planning → use brainstorming.** Use the **brainstorming** workflow for planning and scoping before implementation.
- **Python ops → always `uv`.** Install, lock, sync, and run via `uv`.
- **Validation → Pydantic-first.** New structures crossing a boundary (API, ingestion, LLM I/O, config) are Pydantic models with explicit types.

## Open technical decisions

1. Query input: structured filters first (cheaper, robust) vs. leading with conversational AI input.

*(Resolved: social sourcing is authorized-only — venue-connected IG/FB via Graph API + manual curation as cold-start bridge; never scrape unauthorized feeds. See Data sources.)*

## Domain glossary

- **Event record / canonical event:** the single deduplicated representation of an event, regardless of how many sources reported it.
- **Active index:** the set of future/ongoing events served to users.
- **Venue registry:** curated table of venues with geocoded `place_id`; events inherit their venue's location, and it's the canonical venue key for dedup.
- **Venue profile:** a summary of what a venue *usually does*, built from public third-party sources; powers "check this place" suggestions and parsing/ranking priors — never itself an event.
- **Archive:** expired events retained (not served) for dedup, analytics, recommender training, and user history; hard-deleted only after a retention window.
- **Shortlist:** the AI-narrowed, preference-ranked set of real events presented for swipe/select.
- **Agenda:** the user's chosen set of events.
- **Dismissed set:** events a user swiped left — permanently hidden from that user's shortlist and treated as a negative ranking signal.
- **Organizer push:** events submitted directly by a venue/organizer via their dashboard.
- **Research agent:** an AI extraction agent that reads public venue program pages (no API/scraper available) and proposes events for validation + moderation; extracts, never fabricates.
- **AI flyer:** an AI-generated, clearly-labelled presentational image for an event that lacks usable artwork; carries no facts of its own — all facts come from the event record.
- **"Like a local":** surfacing the real local scene (incl. social-only events) to residents and tourists alike.

## Working agreements for AI assistants

- Plan with **brainstorming** first; implement through the **feature-dev** plugin; fetch current docs via **context7**; route all LLM calls through the **ai-hub** skills; manage Python with **uv**; model boundaries with **Pydantic**.
- Default to clear, well-typed, tested code; prefer simple, readable solutions over clever ones.
- When a change touches ingestion or dedup logic, preserve the canonical-event and source-link invariants above.
- Never add a code path that can surface an event absent from the index or strip its source attribution.
- Keep all user-facing strings translatable (no hard-coded copy).
- Ask before introducing a new external dependency or data source.
