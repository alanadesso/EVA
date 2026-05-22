import type { Locale } from "@/i18n/config";
import type { EventRecord } from "./types";

/**
 * Format an event's date/time range for display, resolved in the venue's local
 * timezone (Lugano = Europe/Zurich). Times are stored in UTC in the contract.
 */
export function formatEventWhen(event: EventRecord, locale: Locale): string {
  const tz = event.venue.timezone || "Europe/Zurich";
  const start = new Date(event.starts_at);

  const dayFmt = new Intl.DateTimeFormat(locale, {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: tz,
  });
  const timeFmt = new Intl.DateTimeFormat(locale, {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: tz,
  });

  const startDay = dayFmt.format(start);
  const startTime = timeFmt.format(start);

  if (!event.ends_at) {
    return `${startDay} · ${startTime}`;
  }

  const end = new Date(event.ends_at);
  const endDay = dayFmt.format(end);
  const endTime = timeFmt.format(end);

  if (startDay === endDay) {
    return `${startDay} · ${startTime}–${endTime}`;
  }
  return `${startDay} ${startTime} – ${endDay} ${endTime}`;
}
