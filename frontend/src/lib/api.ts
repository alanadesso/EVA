import type { EventRecord } from "./types";
import { MOCK_SHORTLIST } from "./mock";

/**
 * Base URL of the FastAPI backend. The frontend is a static export wrapped in
 * Capacitor, so it talks to the API CROSS-ORIGIN (no /api rewrite proxy is
 * possible). Configure via NEXT_PUBLIC_API_URL; defaults to local dev.
 */
const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/**
 * Fetch the preference-ranked shortlist of real events.
 * On any failure (backend down, network, bad payload) we fall back to the local
 * mock so the deck still renders. The fallback is clearly signalled to the
 * caller via {@link ShortlistResult.usedFallback}.
 */
export interface ShortlistResult {
  events: EventRecord[];
  usedFallback: boolean;
}

/**
 * Fetch the ranked shortlist.
 *
 * @param city - Optional city id (e.g. `"lugano"`). When provided, appended as
 *   `?city=<id>` so the backend scopes ingestion + ranking to that city. Omit
 *   to use the backend's default city.
 * @param q - Optional free-text query. When provided, appended as `?q=<text>`
 *   so the backend can route ranking through its LLM re-rank seam. Callers
 *   should debounce (e.g. 350ms idle or on Enter) — do NOT call per keystroke.
 *
 * Backward-compatible: calling `fetchShortlist()` with no args preserves the
 * previous behavior.
 */
export async function fetchShortlist(
  city?: string,
  q?: string,
): Promise<ShortlistResult> {
  try {
    const params = new URLSearchParams();
    if (city) params.set("city", city);
    if (q && q.trim().length > 0) params.set("q", q.trim());
    const qs = params.toString();
    const url = `${API_URL}/shortlist${qs ? `?${qs}` : ""}`;
    const res = await fetch(url, {
      headers: { Accept: "application/json" },
    });
    if (!res.ok) {
      throw new Error(`Shortlist request failed: ${res.status}`);
    }
    const data = (await res.json()) as unknown;
    const events = normalizeShortlist(data);
    if (events.length === 0) {
      return { events, usedFallback: false };
    }
    return { events, usedFallback: false };
  } catch {
    return { events: MOCK_SHORTLIST, usedFallback: true };
  }
}

/**
 * Accept either a bare array or a `{ events: [...] }` envelope, since the exact
 * backend shape may evolve. Anything unexpected throws -> mock fallback.
 */
function normalizeShortlist(data: unknown): EventRecord[] {
  if (Array.isArray(data)) {
    return data as EventRecord[];
  }
  if (
    data &&
    typeof data === "object" &&
    Array.isArray((data as { events?: unknown }).events)
  ) {
    return (data as { events: EventRecord[] }).events;
  }
  throw new Error("Unexpected shortlist payload shape");
}

/**
 * Minimal shape of a venue card returned by `/places`. The authoritative type
 * lives in the Places workstream; this is the lowest-common-denominator
 * contract the api layer needs to validate the payload.
 */
export interface PlaceCard {
  id: string;
  venue: { name: string };
  vibe: string;
  sources: { url: string }[];
}

/**
 * Fetch the AI-generated venue cards for a city.
 *
 * Stub: falls back to `[]` on any error (backend down, network, bad payload, or
 * `/places` not implemented yet). Keeps the Places view renderable while the
 * backend lands.
 */
export async function fetchPlaces(city?: string): Promise<PlaceCard[]> {
  try {
    const params = new URLSearchParams();
    if (city) params.set("city", city);
    const qs = params.toString();
    const url = `${API_URL}/places${qs ? `?${qs}` : ""}`;
    const res = await fetch(url, {
      headers: { Accept: "application/json" },
    });
    if (!res.ok) {
      throw new Error(`Places request failed: ${res.status}`);
    }
    const data = (await res.json()) as unknown;
    if (Array.isArray(data)) {
      return data as PlaceCard[];
    }
    if (
      data &&
      typeof data === "object" &&
      Array.isArray((data as { places?: unknown }).places)
    ) {
      return (data as { places: PlaceCard[] }).places;
    }
    return [];
  } catch {
    return [];
  }
}
