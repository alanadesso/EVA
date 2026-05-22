/**
 * Pure, side-effect-free event filtering used by Browse and the deck prefilter.
 *
 * Date presets are resolved in the venue's local timezone (Lugano =
 * Europe/Zurich by default — the contract stores times in UTC). Radius uses the
 * haversine great-circle distance; an event whose venue lacks coordinates is
 * excluded when a radius is requested (rather than crashing or silently passing).
 */

import type { EventCategory, EventRecord } from "./types";

const DEFAULT_TZ = "Europe/Zurich";

export type DatePreset = "anytime" | "today" | "weekend" | "week";

export interface FilterOptions {
  categories?: EventCategory[];
  datePreset?: DatePreset;
  text?: string;
  center?: { lat: number; lon: number };
  radiusKm?: number;
  excludeIds?: Set<string>;
}

export interface LatLon {
  lat: number;
  lon: number;
}

const EARTH_RADIUS_KM = 6371;

/** Great-circle distance in kilometres between two lat/lon points. */
export function haversineKm(a: LatLon, b: LatLon): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(b.lat - a.lat);
  const dLon = toRad(b.lon - a.lon);
  const lat1 = toRad(a.lat);
  const lat2 = toRad(b.lat);

  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(h)));
}

/**
 * The Y/M/D of a UTC instant, as seen in a given IANA timezone. Used so "today"
 * etc. are anchored to the venue's local calendar, not the runtime's.
 */
function ymdInTz(date: Date, tz: string): { y: number; m: number; d: number } {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: tz,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const get = (type: string) =>
    Number(parts.find((p) => p.type === type)?.value ?? "0");
  return { y: get("year"), m: get("month"), d: get("day") };
}

/** Day index 0..6 (Sun..Sat) for a UTC instant as seen in a timezone. */
function weekdayInTz(date: Date, tz: string): number {
  const name = new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    weekday: "short",
  }).format(date);
  return ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(name);
}

/** Whole-day difference (event day − today) in the venue timezone. */
function dayOffset(eventStart: Date, now: Date, tz: string): number {
  const a = ymdInTz(now, tz);
  const b = ymdInTz(eventStart, tz);
  // Compare as UTC-midnight day numbers; only the date components matter.
  const dayA = Date.UTC(a.y, a.m - 1, a.d) / 86_400_000;
  const dayB = Date.UTC(b.y, b.m - 1, b.d) / 86_400_000;
  return dayB - dayA;
}

function matchesDatePreset(
  event: EventRecord,
  preset: DatePreset,
  now: Date,
): boolean {
  if (preset === "anytime") return true;

  const tz = event.venue.timezone || DEFAULT_TZ;
  const start = new Date(event.starts_at);
  const offset = dayOffset(start, now, tz);

  switch (preset) {
    case "today":
      return offset === 0;
    case "week":
      // Today through the next 7 days inclusive.
      return offset >= 0 && offset <= 7;
    case "weekend": {
      // Upcoming Saturday + Sunday (this week's if still ahead, else next).
      const todayDow = weekdayInTz(now, tz); // 0=Sun..6=Sat
      // Days until the upcoming Saturday (0 if today is Sat).
      const daysToSat = (6 - todayDow + 7) % 7;
      const daysToSun = daysToSat + 1;
      return offset === daysToSat || offset === daysToSun;
    }
    default:
      return true;
  }
}

/** Apply the requested filters and return the surviving events (order preserved). */
export function filterEvents(
  events: EventRecord[],
  opts: FilterOptions = {},
): EventRecord[] {
  const { categories, datePreset, text, center, radiusKm, excludeIds } = opts;
  const now = new Date();
  const query = text?.trim().toLowerCase() ?? "";
  const categorySet =
    categories && categories.length > 0 ? new Set(categories) : null;
  const useRadius = !!center && typeof radiusKm === "number" && radiusKm > 0;

  return events.filter((event) => {
    if (excludeIds?.has(event.id)) return false;

    if (categorySet && !categorySet.has(event.category)) return false;

    if (datePreset && !matchesDatePreset(event, datePreset, now)) return false;

    if (query) {
      const haystack = `${event.title} ${event.venue.name}`.toLowerCase();
      if (!haystack.includes(query)) return false;
    }

    if (useRadius) {
      const { latitude, longitude } = event.venue;
      if (latitude == null || longitude == null) return false;
      const dist = haversineKm(center!, { lat: latitude, lon: longitude });
      if (dist > radiusKm!) return false;
    }

    return true;
  });
}
