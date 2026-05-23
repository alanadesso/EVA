# API keys — current status & how to get the missing ones

> **TL;DR.** Most things work without keys (open-source paths). Three keys would
> meaningfully expand what the demo can do: **PredictHQ**, **Reddit**, **Tavily**.
> A fourth, **Google Maps**, only needs *fixing* (your current value is rejected).
> Everything else is "next" or optional.

## Status (verified live during this session, 2026-05)

| Integration | Env key(s) | Status | What it unlocks |
|---|---|---|---|
| Adesso **AI Hub** | `AIHUB_API_KEY` (+ base url, model) | ✅ **works** | Every LLM call (query parsing, ranking, extraction, IT translation, AI place cards) |
| **Ticketmaster** Discovery | `TICKETMASTER_CONSUMER_KEY` | ✅ **works** (32 chars) | Real Lugano-area events on `/shortlist` |
| **OpenStreetMap** (Nominatim, Overpass) | `WIKIMEDIA_USER_AGENT` (no key) | ✅ keyless | Geocoding, OSM venue signals, map tiles, Wikimedia images |
| **Google Maps** | `GOOGLE_MAPS_API_KEY` | ❌ **REQUEST_DENIED** — needs fixing | Venue `place_id` + reviews/types signal |
| **PredictHQ** | `PREDICTHQ_TOKEN` | ❌ 401 (placeholder) | Open events API with geo radius — biggest variety win |
| **Reddit** | `REDDIT_CLIENT_ID/SECRET/USER_AGENT` | ❌ empty | "Vibe" signals for AI place cards + venue profiler |
| **Tavily** (web search) | `TAVILY_API_KEY` | ❌ empty | Public web mentions for venue profiler / place cards |
| **Apify** | `APIFY_DEFAULT_KEY` | ⚠️ valid token, **FREE credits exhausted** | JS-rendering scraper for sites the raw HTTP path can't read |
| **Eventfrog** | `EVENTFROG_API_KEY` | ❌ placeholder (partner-gated) | Defer — needs partnership |
| **Songkick** | `SONGKICK_API_KEY` | ❌ empty (partner-gated) | Defer — public API mostly closed |
| **Bandsintown** | `BANDSINTOWN_APP_ID` | ❌ empty (artist-scoped anyway) | Defer — no city-wide endpoint |
| **Supabase** | `SUPABASE_URL/KEY` | ❌ empty (intentionally) | Switch the store later: `STORE_BACKEND=supabase` |
| **Unsplash** | `UNSPLASH_ACCESS_KEY` | ❌ empty (optional) | Fallback for AI place card images when Wikimedia misses |
| Sentry / PostHog | `SENTRY_DSN`, `POSTHOG_API_KEY`, `NEXT_PUBLIC_*` | ❌ empty (optional) | Error + product analytics |

## What I actually need from you (in priority order)

### 🔥 1. PredictHQ — biggest variety win, ~3 min to get
Open events API with `lat/lon + radius` — works for all three cities (Lugano / Basel / Milano).

1. Open **https://www.predicthq.com/signup** and create a free account.
2. Verify email, sign in to the developer dashboard.
3. Sidebar → **API Tokens** → **Create token**. Give it a name (e.g. `eva-poc`).
4. Copy the token (long opaque string).
5. Paste it into `.env`:
   ```
   PREDICTHQ_TOKEN=<your-token>
   ```
6. Test it: `curl -H "Authorization: Bearer $PREDICTHQ_TOKEN" "https://api.predicthq.com/v1/events/?within=25km@46.0037,8.9511&limit=3"` should return JSON.

### 🔥 2. Reddit — "vibe" signal for AI place cards, ~5 min
Required for the venue profiler's Reddit gather and (indirectly) the AI place cards.

1. Open **https://www.reddit.com/prefs/apps** (sign in with a normal Reddit account).
2. Scroll to the bottom → **"are you a developer? create an app..."**.
3. Fill in:
   - **name:** `eva-venue-profiler`
   - **type:** select **"script"** (single-user, read-only client-credentials).
   - **redirect uri:** `http://localhost:8000/callback` (anything — script type doesn't use it but the field is required).
4. Click **create app**.
5. Copy:
   - The **id under the app name** (short string, ~14 chars) → `REDDIT_CLIENT_ID`.
   - The **secret** (long) → `REDDIT_CLIENT_SECRET`.
6. Choose a descriptive `REDDIT_USER_AGENT` per Reddit's rules — e.g.
   `eva-venue-profiler/0.1 by u/yourusername`.
7. Paste all three into `.env`.

### 🔥 3. Tavily — public web mentions for venue profiler, ~2 min
1. Open **https://app.tavily.com** and sign up (Google / email).
2. After login the **API Keys** tab shows your key (`tvly-...`).
3. Paste it into `.env`:
   ```
   TAVILY_API_KEY=tvly-...
   ```

### 🔥 4. Google Maps — fix the existing key, ~5 min
Your current value comes back as `REQUEST_DENIED`. Likely cause: the key has **HTTP referrer restrictions** (for browser use) but our backend calls it server-side, or the **Geocoding/Places APIs aren't enabled** on the project.

1. Open **https://console.cloud.google.com/apis/credentials**.
2. Click the existing **API key** (or create a new one: *Credentials → Create credentials → API key*).
3. Under **Application restrictions**, choose **None** (or **IP addresses** + add your IP). **Do not** use "HTTP referrers" — that's for browser keys.
4. Under **API restrictions**, choose **Restrict key** and enable both:
   - **Geocoding API**
   - **Places API (New)** or **Places API**
5. Save. Then in the left sidebar **APIs & Services → Library**, enable those two APIs on the project if they show as not enabled.
6. Test it: `curl "https://maps.googleapis.com/maps/api/geocode/json?address=LAC+Lugano&key=$GOOGLE_MAPS_API_KEY"` — `status` should be `OK`.

### ⚡ 5. Unsplash — fallback image API for AI place cards, ~2 min (optional)
The AI place cards primarily use **Wikimedia Commons** (no key). Unsplash is a backup when Wikimedia returns nothing.

1. Open **https://unsplash.com/oauth/applications** and sign in / sign up.
2. **New Application** → accept the API guidelines.
3. Fill in any app name/description for development.
4. After creation, copy the **Access Key** (not the Secret Key).
5. Paste into `.env`:
   ```
   UNSPLASH_ACCESS_KEY=<access-key>
   ```
Free tier: 50 req/h, fine for the demo.

## Defer for later (no action needed now)

- **Apify** — you already have a valid token; FREE credits reset monthly. The integration is built; once credits return, `APIFY_RESEARCH_ENABLED=true` lets `scripts/ingest_research.py` render JS-heavy event pages.
- **Supabase** — placeholders kept. When you want it: create a project, run `backend/supabase/schema.sql` in the SQL editor, set `SUPABASE_URL` + `SUPABASE_KEY`, set `STORE_BACKEND=supabase`. No code change.
- **Eventfrog / Songkick** — partner-gated; reach out to partnerships when ready. Adapters are in place to plug a key into.
- **Sentry / PostHog** — useful in production. Both have free tiers; signup is a 1-min self-serve.

## How key changes flow through the app

- Edit `.env` (gitignored) — no restart of `npm run dev` needed; backend `uvicorn --reload` picks settings up on next request because `get_settings()` is `@lru_cache`d **per-process**, so a uvicorn reload (touch any backend file or restart the server) is needed when you add a backend key.
- Frontend `NEXT_PUBLIC_*` keys (Sentry/PostHog DSN) require a `npm run dev` restart.
- After adding a source key: run `cd backend && uv run python scripts/ingest.py --per-source 5` to populate the store with fresh events.

## Quick health check

After updating `.env`, this prints which integrations the backend considers live:

```bash
cd backend && uv run python -c "
from eva_api.settings import get_settings
s = get_settings()
for k in ['aihub_api_key','ticketmaster_consumer_key','google_maps_api_key',
         'predicthq_token','reddit_client_id','tavily_api_key',
         'apify_default_key','unsplash_access_key','sentry_dsn',
         'supabase_url','supabase_key']:
    v = getattr(s, k)
    print(f'{k:30s}: {\"set\" if v else \"empty\"}')
"
```
