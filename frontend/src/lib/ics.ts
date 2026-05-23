/**
 * iCalendar (.ics) generation for agenda export — RFC 5545.
 *
 * Pure, client-safe helpers: `eventToICS` builds a single VEVENT-bearing
 * VCALENDAR, `eventsToICS` builds one VCALENDAR with many VEVENTs, and
 * `downloadICS` triggers a browser download of the produced text.
 *
 * All facts come from the canonical {@link EventRecord} — nothing is invented.
 * Times are emitted in UTC basic format (`YYYYMMDDTHHMMSSZ`) per the contract,
 * which stores `starts_at` / `ends_at` as UTC ISO 8601.
 */

import type { EventRecord } from "./types";

const PRODID = "-//EVA//Lugano Event Aggregator//EN";

/** Default duration when an event has no `ends_at`, in milliseconds (2h). */
const DEFAULT_DURATION_MS = 2 * 60 * 60 * 1000;

/**
 * Escape a TEXT value per RFC 5545 §3.3.11: backslash, semicolon, comma, and
 * newlines are escaped; CR is dropped so a stray CRLF doesn't double up.
 */
function escapeText(value: string): string {
  return value
    .replace(/\\/g, "\\\\")
    .replace(/;/g, "\\;")
    .replace(/,/g, "\\,")
    .replace(/\r\n|\r|\n/g, "\\n");
}

/**
 * Format a Date as a UTC date-time in iCalendar basic format:
 * `YYYYMMDDTHHMMSSZ`. Returns null for an invalid/unparseable date.
 */
function toICSDate(date: Date): string | null {
  if (Number.isNaN(date.getTime())) return null;
  const pad = (n: number) => String(n).padStart(2, "0");
  return (
    `${date.getUTCFullYear()}${pad(date.getUTCMonth() + 1)}${pad(date.getUTCDate())}` +
    `T${pad(date.getUTCHours())}${pad(date.getUTCMinutes())}${pad(date.getUTCSeconds())}Z`
  );
}

/**
 * Fold a content line to <=75 octets per RFC 5545 §3.1. Continuation lines
 * begin with a single space. We fold on character boundaries (ASCII-safe for
 * the basic-Latin content we emit; multibyte content stays well under typical
 * limits given short field values).
 */
function foldLine(line: string): string {
  if (line.length <= 75) return line;
  const parts: string[] = [];
  let rest = line;
  parts.push(rest.slice(0, 75));
  rest = rest.slice(75);
  while (rest.length > 74) {
    parts.push(" " + rest.slice(0, 74));
    rest = rest.slice(74);
  }
  if (rest.length > 0) parts.push(" " + rest);
  return parts.join("\r\n");
}

/** Join property lines with CRLF, folding each to spec length. */
function joinLines(lines: string[]): string {
  return lines.map(foldLine).join("\r\n");
}

/** Build the VEVENT body lines (no BEGIN/END VCALENDAR) for one event. */
function veventLines(event: EventRecord, dtstamp: string): string[] {
  const lines: string[] = ["BEGIN:VEVENT"];

  lines.push(`UID:${event.id}@eva`);
  lines.push(`DTSTAMP:${dtstamp}`);

  const start = toICSDate(new Date(event.starts_at));
  if (start) lines.push(`DTSTART:${start}`);

  // Use explicit end when present; otherwise default to +2h from a valid start.
  let end: string | null = null;
  if (event.ends_at) {
    end = toICSDate(new Date(event.ends_at));
  } else if (start) {
    end = toICSDate(new Date(new Date(event.starts_at).getTime() + DEFAULT_DURATION_MS));
  }
  if (end) lines.push(`DTEND:${end}`);

  lines.push(`SUMMARY:${escapeText(event.title)}`);

  const locationParts = [event.venue.name];
  if (event.venue.city) locationParts.push(event.venue.city);
  lines.push(`LOCATION:${escapeText(locationParts.join(", "))}`);

  const primarySource = event.sources[0];
  const descriptionParts: string[] = [];
  if (event.description) descriptionParts.push(event.description);
  if (primarySource) descriptionParts.push(`Source: ${primarySource.url}`);
  if (descriptionParts.length > 0) {
    lines.push(`DESCRIPTION:${escapeText(descriptionParts.join("\n\n"))}`);
  }

  if (primarySource) lines.push(`URL:${escapeText(primarySource.url)}`);

  lines.push("END:VEVENT");
  return lines;
}

/** Build a complete VCALENDAR wrapping the given VEVENT bodies. */
function wrapCalendar(veventBlocks: string[][]): string {
  const lines: string[] = ["BEGIN:VCALENDAR", "VERSION:2.0", `PRODID:${PRODID}`, "CALSCALE:GREGORIAN"];
  for (const block of veventBlocks) lines.push(...block);
  lines.push("END:VCALENDAR");
  // Trailing CRLF is conventional for .ics files.
  return joinLines(lines) + "\r\n";
}

/** Serialize a single event to a full VCALENDAR string. */
export function eventToICS(event: EventRecord): string {
  const dtstamp = toICSDate(new Date()) ?? "19700101T000000Z";
  return wrapCalendar([veventLines(event, dtstamp)]);
}

/** Serialize many events into one VCALENDAR string. */
export function eventsToICS(events: EventRecord[]): string {
  const dtstamp = toICSDate(new Date()) ?? "19700101T000000Z";
  return wrapCalendar(events.map((e) => veventLines(e, dtstamp)));
}

/**
 * Trigger a client-side download of an .ics payload via a temporary anchor.
 * No-op on the server (static export / Capacitor have a real window at runtime).
 */
export function downloadICS(filename: string, ics: string): void {
  if (typeof window === "undefined") return;
  const blob = new Blob([ics], { type: "text/calendar" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
