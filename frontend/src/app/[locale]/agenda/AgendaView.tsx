"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useI18n } from "@/i18n/I18nProvider";
import { formatEventWhen } from "@/lib/format";
import { eventToICS, eventsToICS, downloadICS } from "@/lib/ics";
import { EventCard } from "@/components/EventCard";
import { useAgenda } from "@/lib/store/AppStateProvider";
import type { AgendaItem } from "@/lib/store/AppStateProvider";
import type { EventRecord } from "@/lib/types";
import type { Locale } from "@/i18n/config";

/** A filesystem-safe slug for an .ics filename, derived from the event. */
function slugify(event: EventRecord): string {
  const base = event.title
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
  return base || `event-${event.id}`;
}

/**
 * Resolve an event's effective end instant for overlap testing. Events without
 * an explicit end are treated as ending at start (instantaneous) so an event
 * only conflicts when its actual times overlap another's.
 */
function range(event: EventRecord): { start: number; end: number } {
  const start = new Date(event.starts_at).getTime();
  const end = event.ends_at ? new Date(event.ends_at).getTime() : start;
  return { start, end: Math.max(end, start) };
}

/** Two events conflict when their [start, end] ranges strictly overlap. */
function overlaps(a: EventRecord, b: EventRecord): boolean {
  const ra = range(a);
  const rb = range(b);
  return ra.start < rb.end && rb.start < ra.end;
}

/** A stable per-day key in the venue's local timezone for grouping. */
function dayKey(event: EventRecord): string {
  const tz = event.venue.timezone || "Europe/Zurich";
  // en-CA yields YYYY-MM-DD which sorts lexically and groups cleanly.
  return new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    timeZone: tz,
  }).format(new Date(event.starts_at));
}

/** A human day header label in the active locale + venue timezone. */
function dayLabel(event: EventRecord, locale: Locale): string {
  const tz = event.venue.timezone || "Europe/Zurich";
  return new Intl.DateTimeFormat(locale, {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: tz,
  }).format(new Date(event.starts_at));
}

export function AgendaView() {
  const { t, locale } = useI18n();
  const agenda = useAgenda();

  // Sort by start time; group into contiguous day buckets.
  const { sorted, conflicting, groups } = useMemo(() => {
    const sortedItems = [...agenda.items].sort(
      (a, b) =>
        new Date(a.event.starts_at).getTime() - new Date(b.event.starts_at).getTime(),
    );

    // Mark every event that overlaps at least one other agenda event.
    const conflictSet = new Set<string>();
    for (let i = 0; i < sortedItems.length; i++) {
      for (let j = i + 1; j < sortedItems.length; j++) {
        if (overlaps(sortedItems[i].event, sortedItems[j].event)) {
          conflictSet.add(sortedItems[i].event.id);
          conflictSet.add(sortedItems[j].event.id);
        }
      }
    }

    const dayGroups: { key: string; label: string; items: AgendaItem[] }[] = [];
    for (const item of sortedItems) {
      const key = dayKey(item.event);
      const last = dayGroups[dayGroups.length - 1];
      if (last && last.key === key) {
        last.items.push(item);
      } else {
        dayGroups.push({ key, label: dayLabel(item.event, locale), items: [item] });
      }
    }

    return { sorted: sortedItems, conflicting: conflictSet, groups: dayGroups };
  }, [agenda.items, locale]);

  const onExportAll = () => {
    const all = sorted.map((i) => i.event);
    downloadICS("eva-agenda.ics", eventsToICS(all));
  };

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-md flex-col px-5 py-8">
      <header className="mb-6 flex items-center justify-between gap-3">
        <Link
          href={`/${locale}`}
          className="grid h-10 w-10 shrink-0 place-items-center rounded-pill border-2 border-border bg-surface text-text"
          aria-label={t("app.name")}
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M19 12H5M11 18l-6-6 6-6" />
          </svg>
        </Link>
        <div className="text-right">
          <h1 className="font-display text-xl font-bold">{t("agenda.title")}</h1>
          <p className="text-xs text-muted">{t("agenda.subtitle")}</p>
        </div>
      </header>

      {sorted.length === 0 ? (
        <div className="flex flex-1 items-center justify-center text-center">
          <p className="max-w-xs text-muted">{t("agenda.empty")}</p>
        </div>
      ) : (
        <>
          <button
            type="button"
            onClick={onExportAll}
            className="mb-6 inline-flex w-full items-center justify-center gap-2 rounded-pill px-5 py-3 text-sm font-bold shadow-elevation-1 transition-transform active:scale-95"
            style={{ backgroundColor: "var(--accent)", color: "var(--accent-foreground)" }}
          >
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M8 2v4M16 2v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z" />
            </svg>
            {t("agenda.exportAll")}
          </button>

          <div className="flex flex-col gap-8">
            {groups.map((group) => (
              <section key={group.key} aria-label={group.label}>
                <h2 className="mb-3 font-display text-sm font-bold uppercase tracking-wider text-muted">
                  {group.label}
                </h2>

                <ul className="flex flex-col gap-5">
                  {group.items.map(({ event, addedAt }) => {
                    const hasConflict = conflicting.has(event.id);
                    const addedDate = new Intl.DateTimeFormat(locale, {
                      day: "numeric",
                      month: "short",
                      year: "numeric",
                    }).format(new Date(addedAt));

                    return (
                      <li key={event.id} className="flex flex-col gap-3">
                        <div className="h-[26rem]">
                          <EventCard event={event} />
                        </div>

                        {hasConflict && (
                          <p
                            role="status"
                            className="inline-flex items-center gap-2 rounded-pill px-3 py-1.5 text-xs font-semibold"
                            style={{ backgroundColor: "var(--surface-2)", color: "var(--dismiss)" }}
                          >
                            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                              <path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
                            </svg>
                            {t("agenda.conflict")}
                          </p>
                        )}

                        <p className="text-xs text-muted">
                          {t("agenda.addedOn", { date: addedDate })}
                          {" · "}
                          {formatEventWhen(event, locale)}
                        </p>

                        <div className="flex flex-wrap items-center gap-3">
                          <button
                            type="button"
                            onClick={() =>
                              downloadICS(`${slugify(event)}.ics`, eventToICS(event))
                            }
                            className="inline-flex items-center gap-2 rounded-pill px-4 py-2.5 text-sm font-bold shadow-elevation-1 transition-transform active:scale-95"
                            style={{ backgroundColor: "var(--accent)", color: "var(--accent-foreground)" }}
                          >
                            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                              <path d="M8 2v4M16 2v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z" />
                            </svg>
                            {t("agenda.exportEvent")}
                          </button>

                          <button
                            type="button"
                            onClick={() => agenda.remove(event.id)}
                            className="inline-flex items-center gap-2 rounded-pill border-2 px-4 py-2.5 text-sm font-bold transition-transform active:scale-95"
                            style={{ borderColor: "var(--dismiss)", color: "var(--dismiss)", backgroundColor: "var(--surface)" }}
                          >
                            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" aria-hidden="true">
                              <path d="M18 6 6 18M6 6l12 12" />
                            </svg>
                            {t("agenda.remove")}
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))}
          </div>
        </>
      )}
    </main>
  );
}
