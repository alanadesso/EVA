"use client";

/**
 * USER SETTINGS view.
 *
 * Reads/writes the preference profile through the documented store contract
 * (`usePreferences` / `useAgenda` / `useDismissed`) — it does not touch the
 * store internals. All copy is translated via `t()`; layout is mobile-first,
 * tokens-only, WCAG-AA, and respects reduced motion (no custom animation here).
 */

import { useCallback, useEffect, useId, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useI18n } from "@/i18n/I18nProvider";
import {
  useAgenda,
  useDismissed,
  usePreferences,
  type ThemeMode,
} from "@/lib/store/AppStateProvider";
import { EVENT_CATEGORIES, type EventCategory } from "@/lib/types";
import { CategoryChip } from "@/components/CategoryChip";
import { CITIES, cityIdFromName, type CityPreset } from "@/lib/cities";
import { locales, type Locale } from "@/i18n/config";

const RADIUS_MIN = 1;
const RADIUS_MAX = 100;

// The store persists dismissed event ids under this key. We never write it
// here — for "clear dismissed" we read the current ids and call the store's
// public `unhide` for each, so the store stays the single source of truth.
const KEY_DISMISSED = "eva.dismissed";

const THEME_OPTIONS: { value: ThemeMode; labelKey: string }[] = [
  { value: "light", labelKey: "settings.themeLight" },
  { value: "dark", labelKey: "settings.themeDark" },
  { value: "system", labelKey: "settings.themeSystem" },
];

export function SettingsView() {
  const { t, locale } = useI18n();
  const router = useRouter();
  const pathname = usePathname();
  const { prefs, setInterests, setTheme, setLocation, reset } = usePreferences();
  const agenda = useAgenda();
  const dismissed = useDismissed();

  // Transient confirmation note (the `settings.cleared` toast). Keyed by the
  // action so a fresh click re-announces even if the message text is identical.
  const [note, setNote] = useState<{ key: string; nonce: number } | null>(null);
  const flash = useCallback(() => {
    setNote({ key: "settings.cleared", nonce: Date.now() });
  }, []);
  // Auto-dismiss the note after a short while.
  useEffect(() => {
    if (!note) return;
    const id = window.setTimeout(() => setNote(null), 3000);
    return () => window.clearTimeout(id);
  }, [note]);

  // --- Interests -----------------------------------------------------------
  const toggleInterest = useCallback(
    (category: EventCategory) => {
      const next = prefs.interests.includes(category)
        ? prefs.interests.filter((c) => c !== category)
        : [...prefs.interests, category];
      setInterests(next);
    },
    [prefs.interests, setInterests],
  );

  // --- Location ------------------------------------------------------------
  // City is now chosen from a fixed preset list (CITIES). Selecting a city
  // snaps lat/lon and the default radius to that preset, so the rest of the
  // app (map centre, /shortlist?city=, ingestion) lines up.
  const onCity = useCallback(
    (city: CityPreset) => {
      setLocation({
        city: city.name,
        lat: city.latitude,
        lon: city.longitude,
        radiusKm: city.radiusKm,
      });
    },
    [setLocation],
  );
  const onRadius = useCallback(
    (radiusKm: number) => {
      const clamped = Math.min(RADIUS_MAX, Math.max(RADIUS_MIN, radiusKm));
      setLocation({
        city: prefs.city,
        lat: prefs.lat,
        lon: prefs.lon,
        radiusKm: clamped,
      });
    },
    [prefs.city, prefs.lat, prefs.lon, setLocation],
  );

  // --- Language ------------------------------------------------------------
  // Switching locale = client-side navigation to the same path under the new
  // [locale] segment. No reload — both locale subtrees are statically
  // generated via `generateStaticParams`, so the router push swaps catalogs.
  const onLocale = useCallback(
    (next: Locale) => {
      if (next === locale) return;
      const swapped = pathname.replace(/^\/(en|it)(?=\/|$)/, `/${next}`);
      router.push(swapped);
    },
    [locale, pathname, router],
  );

  const activeCityId = cityIdFromName(prefs.city);

  // --- Data controls -------------------------------------------------------
  const clearDismissed = useCallback(() => {
    if (!window.confirm(t("settings.clearDismissed") + "?")) return;
    // The store doesn't expose a bulk clear or the id list, so read the ids it
    // persists and unhide each via the public mutator (no store edits).
    let ids: string[] = [];
    try {
      const raw = window.localStorage.getItem(KEY_DISMISSED);
      if (raw) ids = JSON.parse(raw) as string[];
    } catch {
      ids = [];
    }
    ids.forEach((id) => dismissed.unhide(id));
    flash();
  }, [dismissed, flash, t]);

  const clearAgenda = useCallback(() => {
    if (!window.confirm(t("settings.clearAgenda") + "?")) return;
    // No bulk clear on the store — remove each saved item via the public API.
    agenda.items.forEach((item) => agenda.remove(item.event.id));
    flash();
  }, [agenda, flash, t]);

  const resetPrefs = useCallback(() => {
    if (!window.confirm(t("settings.reset") + "?")) return;
    reset();
    flash();
  }, [reset, flash, t]);

  const radiusFieldId = useId();

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-2xl flex-col gap-10 px-6 py-12">
      <header className="flex flex-col gap-2">
        <h1 className="font-display text-display-sm font-bold">
          {t("settings.title")}
        </h1>
      </header>

      {/* Interests ----------------------------------------------------- */}
      <Section title={t("settings.interests")} hint={t("settings.interestsHint")}>
        <ul className="flex flex-wrap gap-2" role="group" aria-label={t("settings.interests")}>
          {EVENT_CATEGORIES.map((category) => {
            const selected = prefs.interests.includes(category);
            return (
              <li key={category}>
                <button
                  type="button"
                  aria-pressed={selected}
                  onClick={() => toggleInterest(category)}
                  className={`rounded-pill outline-none ring-accent transition-opacity focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-offset-bg ${
                    selected ? "opacity-100" : "opacity-50 hover:opacity-80"
                  }`}
                >
                  <CategoryChip category={category} variant="solid" />
                </button>
              </li>
            );
          })}
        </ul>
      </Section>

      {/* Appearance / theme -------------------------------------------- */}
      <Section title={t("settings.theme")}>
        <div
          role="radiogroup"
          aria-label={t("settings.theme")}
          className="inline-flex rounded-pill border border-border bg-surface p-1"
        >
          {THEME_OPTIONS.map(({ value, labelKey }) => {
            const active = prefs.theme === value;
            return (
              <button
                key={value}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => setTheme(value)}
                className={`rounded-pill px-4 py-2 text-sm font-semibold outline-none ring-accent transition-colors focus-visible:ring-2 ${
                  active ? "text-accent-foreground" : "text-muted hover:text-text"
                }`}
                style={active ? { backgroundColor: "var(--accent)" } : undefined}
              >
                {t(labelKey)}
              </button>
            );
          })}
        </div>
      </Section>

      {/* Language ------------------------------------------------------- */}
      <Section title={t("settings.language")}>
        <div
          role="radiogroup"
          aria-label={t("settings.language")}
          className="inline-flex rounded-pill border border-border bg-surface p-1"
        >
          {locales.map((code) => {
            const active = locale === code;
            const labelKey =
              code === "it" ? "settings.languageIt" : "settings.languageEn";
            return (
              <button
                key={code}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => onLocale(code)}
                className={`rounded-pill px-4 py-2 text-sm font-semibold outline-none ring-accent transition-colors focus-visible:ring-2 ${
                  active ? "text-accent-foreground" : "text-muted hover:text-text"
                }`}
                style={active ? { backgroundColor: "var(--accent)" } : undefined}
              >
                {t(labelKey)}
              </button>
            );
          })}
        </div>
      </Section>

      {/* Location ------------------------------------------------------- */}
      <Section
        title={t("settings.location")}
        hint={t("settings.cityPickerHint")}
      >
        <div className="flex flex-col gap-5">
          <div className="flex flex-col gap-2">
            <span className="text-sm font-semibold text-text">
              {t("settings.cityPicker")}
            </span>
            <div
              role="radiogroup"
              aria-label={t("settings.cityPicker")}
              className="inline-flex flex-wrap gap-1 rounded-pill border border-border bg-surface p-1"
            >
              {CITIES.map((city) => {
                const active = activeCityId === city.id;
                return (
                  <button
                    key={city.id}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => onCity(city)}
                    className={`rounded-pill px-4 py-2 text-sm font-semibold outline-none ring-accent transition-colors focus-visible:ring-2 ${
                      active ? "text-accent-foreground" : "text-muted hover:text-text"
                    }`}
                    style={active ? { backgroundColor: "var(--accent)" } : undefined}
                  >
                    {t(`cities.${city.id}`)}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <label htmlFor={radiusFieldId} className="text-sm font-semibold text-text">
                {t("settings.radius")}
              </label>
              <span className="text-sm font-semibold text-accent">
                {t("browse.radiusLabel", { km: prefs.radiusKm })}
              </span>
            </div>
            <input
              id={radiusFieldId}
              type="range"
              min={RADIUS_MIN}
              max={RADIUS_MAX}
              step={1}
              value={prefs.radiusKm}
              onChange={(e) => onRadius(Number(e.target.value))}
              aria-valuetext={t("browse.radiusLabel", { km: prefs.radiusKm })}
              className="w-full accent-[var(--accent)]"
            />
          </div>
        </div>
      </Section>

      {/* Data controls -------------------------------------------------- */}
      <Section title={t("settings.data")}>
        <div className="flex flex-col gap-3">
          <DataButton onClick={clearDismissed}>
            {t("settings.clearDismissed")}
          </DataButton>
          <DataButton onClick={clearAgenda}>{t("settings.clearAgenda")}</DataButton>
          <DataButton onClick={resetPrefs} danger>
            {t("settings.reset")}
          </DataButton>
        </div>

        {/* Inline confirmation, announced to assistive tech. */}
        <p
          role="status"
          aria-live="polite"
          className="mt-3 min-h-5 text-sm font-semibold text-success"
        >
          {note ? t(note.key) : ""}
        </p>
      </Section>
    </main>
  );
}

// --- Local presentational helpers ------------------------------------------

function Section({
  title,
  hint,
  children,
}: {
  title: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="font-display text-xl font-bold">{title}</h2>
        {hint && <p className="text-sm text-muted">{hint}</p>}
      </div>
      {children}
    </section>
  );
}

function DataButton({
  onClick,
  danger = false,
  children,
}: {
  onClick: () => void;
  danger?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex w-full items-center justify-between rounded-card border px-4 py-3 text-left text-sm font-semibold outline-none ring-accent transition-colors focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-offset-bg"
      style={
        danger
          ? { borderColor: "var(--danger)", color: "var(--danger)" }
          : { borderColor: "var(--border)", color: "var(--text)" }
      }
    >
      {children}
      <svg
        aria-hidden="true"
        viewBox="0 0 24 24"
        width="18"
        height="18"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M9 6l6 6-6 6" />
      </svg>
    </button>
  );
}
