"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useI18n } from "@/i18n/I18nProvider";
import { fetchShortlist } from "@/lib/api";
import type { EventCategory, EventRecord } from "@/lib/types";
import { EVENT_CATEGORIES } from "@/lib/types";
import { filterEvents, type DatePreset } from "@/lib/filter";
import { CategoryChip } from "@/components/CategoryChip";
import { EventCard } from "@/components/EventCard";
import { EventActions } from "@/components/EventActions";
import { useDismissed, usePreferences } from "@/lib/store/AppStateProvider";
import { cityIdFromName } from "@/lib/cities";

/**
 * Debounce window for forwarding the search text to the backend re-rank seam.
 * Avoids a request per keystroke when Smart search is on; the user can also
 * commit instantly by pressing Enter (see the input's onKeyDown).
 */
const SMART_DEBOUNCE_MS = 350;

type LoadState =
  | { phase: "loading" }
  | { phase: "ready"; events: EventRecord[]; usedFallback: boolean };

const DATE_PRESETS: { value: DatePreset; labelKey: string }[] = [
  { value: "anytime", labelKey: "browse.dateAnytime" },
  { value: "today", labelKey: "browse.dateToday" },
  { value: "weekend", labelKey: "browse.dateWeekend" },
  { value: "week", labelKey: "browse.dateWeek" },
];

const RADIUS_MIN = 1;
const RADIUS_MAX = 100;

export function BrowseView() {
  const { t, locale } = useI18n();
  const { prefs } = usePreferences();
  const dismissed = useDismissed();

  const [state, setState] = useState<LoadState>({ phase: "loading" });

  // Filter state. Defaults come from the user's preference profile (interests +
  // saved radius); the location centre is the preferred lat/lon.
  const [categories, setCategories] = useState<EventCategory[]>(prefs.interests);
  const [datePreset, setDatePreset] = useState<DatePreset>("anytime");
  const [text, setText] = useState("");
  const [radiusKm, setRadiusKm] = useState<number>(prefs.radiusKm);

  // Smart-search routes the text query to the backend re-rank seam (LLM) by
  // appending `?q=<text>` to /shortlist. When off, we keep the existing
  // client-side `filterEvents` text match. PoC: component state only.
  const [smartSearch, setSmartSearch] = useState<boolean>(true);

  // The text we actually send to the backend. Debounced from `text` so we
  // don't fetch per keystroke; Enter forces an immediate commit.
  const [committedQuery, setCommittedQuery] = useState<string>("");

  // Preferences hydrate from localStorage one tick after mount; seed the
  // filter defaults from them once, without clobbering later user edits.
  const [seeded, setSeeded] = useState(false);
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (seeded) return;
    setCategories(prefs.interests);
    setRadiusKm(prefs.radiusKm);
    setSeeded(true);
  }, [prefs.interests, prefs.radiusKm, seeded]);
  /* eslint-enable react-hooks/set-state-in-effect */

  // Resolve the user's stored city name to a known city id (or undefined for
  // free-text / unknown). Forwarded to `/shortlist?city=` so backend scoping
  // matches the user's pick.
  const cityId = useMemo(() => cityIdFromName(prefs.city), [prefs.city]);

  // The query we forward to the backend re-rank seam: only when Smart search
  // is on AND the user has actually typed something. Off => undefined so the
  // backend ranks against preferences only and the client filter takes over.
  const backendQuery = smartSearch ? committedQuery : "";

  useEffect(() => {
    let active = true;
    fetchShortlist(cityId, backendQuery || undefined).then((result) => {
      if (!active) return;
      setState({
        phase: "ready",
        events: result.events,
        usedFallback: result.usedFallback,
      });
    });
    return () => {
      active = false;
    };
  }, [cityId, backendQuery]);

  // Debounce: when Smart search is on, push `text` into `committedQuery` after
  // a quiet 350ms window. When off, leave committedQuery alone (the client
  // filter handles `text` directly). Enter on the input commits immediately.
  useEffect(() => {
    if (!smartSearch) return;
    const id = window.setTimeout(() => {
      setCommittedQuery(text.trim());
    }, SMART_DEBOUNCE_MS);
    return () => window.clearTimeout(id);
  }, [text, smartSearch]);

  const events = useMemo(
    () => (state.phase === "ready" ? state.events : []),
    [state],
  );

  // Dismissed events never appear in Browse — gather the ids that this view's
  // events would match so `filterEvents` can exclude them.
  const excludeIds = useMemo(
    () => new Set(events.filter((e) => dismissed.has(e.id)).map((e) => e.id)),
    [events, dismissed],
  );

  // When Smart search is on the backend already ranked against the query, so
  // we suppress the client-side text contains-match (which would over-filter
  // semantic results that don't share literal tokens). All other filters
  // (category / date / radius / dismissed) still apply.
  const clientText = smartSearch ? "" : text;
  const filtered = useMemo(
    () =>
      filterEvents(events, {
        categories,
        datePreset,
        text: clientText,
        center: { lat: prefs.lat, lon: prefs.lon },
        radiusKm,
        excludeIds,
      }),
    [
      events,
      categories,
      datePreset,
      clientText,
      radiusKm,
      prefs.lat,
      prefs.lon,
      excludeIds,
    ],
  );

  const toggleCategory = (category: EventCategory) => {
    setCategories((current) =>
      current.includes(category)
        ? current.filter((c) => c !== category)
        : [...current, category],
    );
  };

  const clearFilters = () => {
    setCategories([]);
    setDatePreset("anytime");
    setText("");
    setRadiusKm(prefs.radiusKm);
  };

  const hasActiveFilters =
    categories.length > 0 ||
    datePreset !== "anytime" ||
    text.trim().length > 0 ||
    radiusKm !== prefs.radiusKm;

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-6xl flex-col px-5 py-8">
      <header className="mb-6 flex items-start justify-between gap-4">
        <Link
          href={`/${locale}`}
          className="grid h-10 w-10 shrink-0 place-items-center rounded-pill border-2 border-border bg-surface text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2"
          aria-label={t("app.name")}
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
            <path d="M19 12H5M11 18l-6-6 6-6" />
          </svg>
        </Link>
        <div className="flex-1">
          <h1 className="font-display text-3xl font-bold leading-tight">
            {t("browse.title")}
          </h1>
          <p className="mt-1 text-sm text-muted">{t("browse.subtitle")}</p>
        </div>
      </header>

      {/* --- Filter bar --- */}
      <section
        aria-label={t("browse.title")}
        className="mb-6 flex flex-col gap-5 rounded-card border border-border bg-surface p-5 shadow-elevation-1"
      >
        {/* Search */}
        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between gap-3">
            <label htmlFor="browse-search" className="sr-only">
              {t("browse.search")}
            </label>
            <button
              type="button"
              role="switch"
              aria-checked={smartSearch}
              onClick={() => {
                setSmartSearch((on) => {
                  // Turning OFF: clear any committed backend query so the next
                  // fetch goes back to preference-only ranking and the client
                  // filter takes over. Turning ON: commit the current text
                  // immediately (no 350ms wait on the explicit toggle).
                  if (on) {
                    setCommittedQuery("");
                  } else {
                    setCommittedQuery(text.trim());
                  }
                  return !on;
                });
              }}
              className="ml-auto inline-flex items-center gap-2 rounded-pill border-2 border-border bg-surface-2 px-3 py-1.5 text-xs font-bold text-text transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2"
              style={
                smartSearch
                  ? { borderColor: "var(--accent)", color: "var(--accent)" }
                  : undefined
              }
              title={t("browse.semanticHint")}
            >
              <span
                aria-hidden="true"
                className="grid h-4 w-7 place-items-start rounded-pill p-0.5 transition-colors"
                style={{
                  backgroundColor: smartSearch
                    ? "var(--accent)"
                    : "var(--border)",
                }}
              >
                <span
                  className="block h-3 w-3 rounded-pill bg-surface transition-transform"
                  style={{
                    transform: smartSearch
                      ? "translateX(12px)"
                      : "translateX(0)",
                  }}
                />
              </span>
              {t("browse.semantic")}
            </button>
          </div>
          <div className="relative">
            <svg
              aria-hidden="true"
              className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-muted"
              viewBox="0 0 24 24"
              width="18"
              height="18"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <circle cx="11" cy="11" r="7" />
              <path d="m21 21-4.3-4.3" />
            </svg>
            <input
              id="browse-search"
              type="search"
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                // Enter commits the current text to the backend right away,
                // bypassing the 350ms debounce window.
                if (e.key === "Enter" && smartSearch) {
                  e.preventDefault();
                  setCommittedQuery(text.trim());
                }
              }}
              placeholder={t("browse.search")}
              className="w-full rounded-pill border-2 border-border bg-surface-2 py-2.5 pl-11 pr-4 text-sm text-text placeholder:text-muted focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
          </div>
          {smartSearch && (
            <p className="text-xs text-muted">{t("browse.semanticHint")}</p>
          )}
        </div>

        {/* Categories (multi-select toggles) */}
        <fieldset>
          <legend className="mb-2 text-xs font-bold uppercase tracking-wider text-muted">
            {t("browse.filterCategory")}
          </legend>
          <div className="flex flex-wrap gap-2">
            {EVENT_CATEGORIES.map((category) => {
              const selected = categories.includes(category);
              return (
                <button
                  key={category}
                  type="button"
                  onClick={() => toggleCategory(category)}
                  aria-pressed={selected}
                  className={`rounded-pill transition-transform active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 ${
                    selected ? "" : "opacity-55 grayscale hover:opacity-90"
                  }`}
                >
                  <CategoryChip category={category} variant="solid" />
                </button>
              );
            })}
          </div>
        </fieldset>

        <div className="flex flex-col gap-5 sm:flex-row sm:items-end">
          {/* Date — segmented control */}
          <fieldset className="flex-1">
            <legend className="mb-2 text-xs font-bold uppercase tracking-wider text-muted">
              {t("browse.filterDate")}
            </legend>
            <div
              role="radiogroup"
              aria-label={t("browse.filterDate")}
              className="inline-flex flex-wrap gap-1 rounded-pill bg-surface-2 p-1"
            >
              {DATE_PRESETS.map(({ value, labelKey }) => {
                const active = datePreset === value;
                return (
                  <button
                    key={value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => setDatePreset(value)}
                    className="rounded-pill px-4 py-2 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2"
                    style={
                      active
                        ? { backgroundColor: "var(--accent)", color: "var(--accent-foreground)" }
                        : { color: "var(--muted)" }
                    }
                  >
                    {t(labelKey)}
                  </button>
                );
              })}
            </div>
          </fieldset>

          {/* Radius slider */}
          <div className="flex-1">
            <label
              htmlFor="browse-radius"
              className="mb-2 flex items-center justify-between text-xs font-bold uppercase tracking-wider text-muted"
            >
              <span>{t("browse.filterRadius")}</span>
              <span className="text-accent">
                {t("browse.radiusLabel", { km: radiusKm })}
              </span>
            </label>
            <input
              id="browse-radius"
              type="range"
              min={RADIUS_MIN}
              max={RADIUS_MAX}
              step={1}
              value={radiusKm}
              onChange={(e) => setRadiusKm(Number(e.target.value))}
              className="w-full accent-[var(--accent)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2"
              aria-valuetext={t("browse.radiusLabel", { km: radiusKm })}
            />
          </div>
        </div>

        {/* Result count + clear */}
        <div className="flex items-center justify-between gap-4 border-t border-border pt-4">
          <p className="text-sm font-semibold text-text" aria-live="polite">
            {t("browse.resultCount", { count: filtered.length })}
          </p>
          {hasActiveFilters && (
            <button
              type="button"
              onClick={clearFilters}
              className="inline-flex items-center gap-1.5 rounded-pill border-2 border-border bg-surface px-4 py-2 text-sm font-bold text-text transition-transform active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2"
            >
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M18 6 6 18M6 6l12 12" />
              </svg>
              {t("browse.clearFilters")}
            </button>
          )}
        </div>
      </section>

      {/* --- Results --- */}
      {state.phase === "loading" && (
        <div className="flex flex-1 items-center justify-center py-16">
          <p className="animate-pulse text-muted">{t("deck.loading")}</p>
        </div>
      )}

      {state.phase === "ready" && (
        <>
          {state.usedFallback && (
            <div className="mb-5 rounded-card border border-border bg-surface-2 p-4">
              <p className="text-sm font-semibold text-text">
                {t("deck.errorTitle")}
              </p>
              <p className="text-sm text-muted">{t("deck.errorBody")}</p>
            </div>
          )}

          {filtered.length === 0 ? (
            <div className="flex flex-1 items-center justify-center py-16 text-center">
              <p className="max-w-xs text-muted">{t("browse.empty")}</p>
            </div>
          ) : (
            <ul className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
              {filtered.map((event) => (
                <li key={event.id} className="flex flex-col gap-3">
                  <div className="h-96">
                    <EventCard event={event} />
                  </div>
                  <EventActions event={event} />
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </main>
  );
}
