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

export async function fetchShortlist(): Promise<ShortlistResult> {
  try {
    const res = await fetch(`${API_URL}/shortlist`, {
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
