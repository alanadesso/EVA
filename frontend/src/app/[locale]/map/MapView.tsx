"use client";

/**
 * Map view shell: fetches the shortlist, splits events into those with usable
 * coordinates and those without, and renders the header + the client-only map.
 *
 * STATIC-EXPORT SAFETY: Leaflet reads `window` at module-import time, so it must
 * never run during SSG prerender. `MapCanvas` (which imports react-leaflet /
 * leaflet) is loaded via `next/dynamic` with `ssr: false`, keeping it out of the
 * server render entirely. Everything in *this* file is window-safe.
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { useI18n } from "@/i18n/I18nProvider";
import { fetchShortlist } from "@/lib/api";
import type { EventRecord } from "@/lib/types";
import { useDismissed, usePreferences } from "@/lib/store/AppStateProvider";

/** Box used for both the loading and (re)usable map placeholders. */
function MapPlaceholder({ label }: { label: string }) {
  return (
    <div className="grid h-[70vh] place-items-center rounded-card border border-border bg-surface-2">
      <p className="animate-pulse text-muted">{label}</p>
    </div>
  );
}

// react-leaflet / leaflet are pulled in only on the client. The dynamic import
// with `ssr: false` is the load-bearing bit that keeps `output: 'export'` green.
// The `loading` fallback is intentionally copy-free here (it has no i18n
// context); MapView already gates rendering behind its own translated loading
// state, so this fallback only flashes for the Leaflet chunk fetch.
const MapCanvas = dynamic(
  () => import("./MapCanvas").then((m) => m.MapCanvas),
  {
    ssr: false,
    loading: () => <MapPlaceholder label="" />,
  },
);

/** An event known to have plottable coordinates. */
export interface PlottableEvent extends EventRecord {
  venue: EventRecord["venue"] & { latitude: number; longitude: number };
}

function hasCoords(event: EventRecord): event is PlottableEvent {
  const { latitude, longitude } = event.venue;
  return (
    typeof latitude === "number" &&
    Number.isFinite(latitude) &&
    typeof longitude === "number" &&
    Number.isFinite(longitude)
  );
}

type LoadState =
  | { phase: "loading" }
  | { phase: "ready"; events: EventRecord[] };

export function MapView() {
  const { t, locale } = useI18n();
  const [state, setState] = useState<LoadState>({ phase: "loading" });
  const { has: isDismissed } = useDismissed();
  const { prefs } = usePreferences();

  useEffect(() => {
    let active = true;
    fetchShortlist().then((result) => {
      if (!active) return;
      setState({ phase: "ready", events: result.events });
    });
    return () => {
      active = false;
    };
  }, []);

  // Plot only events that have coordinates AND aren't dismissed by this user.
  // Count those dropped solely for missing coordinates so we can show the note.
  const { plottable, missingCount } = useMemo(() => {
    if (state.phase !== "ready") {
      return { plottable: [] as PlottableEvent[], missingCount: 0 };
    }
    const visible = state.events.filter((e) => !isDismissed(e.id));
    const plottable = visible.filter(hasCoords);
    return { plottable, missingCount: visible.length - plottable.length };
    // `isDismissed` identity only changes when the dismissed set changes.
  }, [state, isDismissed]);

  const center: [number, number] = [prefs.lat, prefs.lon];

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-3xl flex-col px-5 py-8">
      <header className="mb-6 flex items-center gap-3">
        <Link
          href={`/${locale}`}
          className="grid h-10 w-10 shrink-0 place-items-center rounded-pill border-2 border-border bg-surface text-text"
          aria-label={t("app.name")}
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M19 12H5M11 18l-6-6 6-6" />
          </svg>
        </Link>
        <div>
          <h1 className="font-display text-xl font-bold">{t("map.title")}</h1>
          <p className="text-xs text-muted">{t("map.subtitle")}</p>
        </div>
      </header>

      {state.phase === "loading" ? (
        <MapPlaceholder label={t("map.loading")} />
      ) : plottable.length === 0 ? (
        <div className="grid h-[70vh] place-items-center rounded-card border border-border bg-surface-2 text-center">
          <p className="max-w-xs px-6 text-muted">{t("map.empty")}</p>
        </div>
      ) : (
        <MapCanvas events={plottable} center={center} />
      )}

      {missingCount > 0 && (
        <p className="mt-3 text-xs text-muted">
          {t("map.missingCoords", { count: missingCount })}
        </p>
      )}
    </main>
  );
}
