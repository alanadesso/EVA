"use client";

/**
 * App-wide client state for EVA, backed by localStorage.
 *
 * The app ships as a static export (`output: 'export'`) wrapped in Capacitor —
 * there is no server runtime, so all of this is client-side. localStorage is
 * only ever touched inside effects (never during render) so that the initial
 * client render matches the SSG'd HTML and there is no hydration mismatch.
 *
 * Public hooks (this is a contract other views build on — do not change shapes):
 *   useAgenda()      — saved events
 *   useDismissed()   — left-swiped / hidden events
 *   usePreferences() — interests, theme, location
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { EventCategory } from "@/lib/types";
import type { EventRecord } from "@/lib/types";

// --- Public types (contract) ---------------------------------------------

export type ThemeMode = "light" | "dark" | "system";

export interface Preferences {
  interests: EventCategory[];
  theme: ThemeMode;
  city: string;
  lat: number;
  lon: number;
  radiusKm: number;
}

export interface AgendaItem {
  event: EventRecord;
  addedAt: string; // ISO 8601
}

export const DEFAULT_PREFERENCES: Preferences = {
  interests: [],
  theme: "system",
  city: "Lugano",
  lat: 46.0037,
  lon: 8.9511,
  radiusKm: 25,
};

// --- Storage keys ----------------------------------------------------------

const KEY_AGENDA = "eva.agenda";
const KEY_DISMISSED = "eva.dismissed";
const KEY_PREFERENCES = "eva.preferences";

// --- Storage helpers (SSR/export-safe) -------------------------------------

function readJSON<T>(key: string, fallback: T): T {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

function writeJSON(key: string, value: unknown): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* quota / private mode — ignore */
  }
}

// --- Context shape ---------------------------------------------------------

interface AppStateValue {
  agenda: AgendaItem[];
  dismissed: string[];
  lastDismissed: string | null;
  preferences: Preferences;

  addToAgenda: (event: EventRecord) => void;
  removeFromAgenda: (id: string) => void;
  hideEvent: (id: string) => void;
  unhideEvent: (id: string) => void;
  undoLastDismiss: () => void;
  setInterests: (c: EventCategory[]) => void;
  setTheme: (t: ThemeMode) => void;
  setLocation: (loc: {
    city: string;
    lat: number;
    lon: number;
    radiusKm: number;
  }) => void;
  resetPreferences: () => void;
}

const AppStateContext = createContext<AppStateValue | null>(null);

// --- Theme application -----------------------------------------------------

/**
 * Apply the chosen theme to <html>:
 *   light  → add `.light`, remove `.dark`   (suppresses the system media query)
 *   dark   → add `.dark`,  remove `.light`
 *   system → remove both explicit classes when matched-light; the
 *            `prefers-color-scheme` media query in globals.css then drives it.
 *            We still toggle `.dark` so JS-readable state stays correct.
 */
function applyTheme(theme: ThemeMode, systemPrefersDark: boolean): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  const resolvedDark = theme === "dark" || (theme === "system" && systemPrefersDark);

  root.classList.toggle("dark", resolvedDark);
  // `.light` only matters for explicit light, to beat the system media query.
  root.classList.toggle("light", theme === "light");
}

// --- Provider --------------------------------------------------------------

export function AppStateProvider({ children }: { children: React.ReactNode }) {
  const [agenda, setAgenda] = useState<AgendaItem[]>([]);
  const [dismissed, setDismissed] = useState<string[]>([]);
  const [lastDismissed, setLastDismissed] = useState<string | null>(null);
  const [preferences, setPreferences] = useState<Preferences>(DEFAULT_PREFERENCES);

  // Track whether we've hydrated from storage yet, so we don't persist the
  // empty initial state over real data before the first read completes.
  const hydrated = useRef(false);

  // Hydrate once on mount. We deliberately read localStorage here (never during
  // render) so the first client render matches the static HTML — then sync the
  // persisted state in. This one-time hydration sync is exactly what the
  // set-state-in-effect rule warns about, so it's disabled for this block.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    setAgenda(readJSON<AgendaItem[]>(KEY_AGENDA, []));
    setDismissed(readJSON<string[]>(KEY_DISMISSED, []));
    setPreferences({
      ...DEFAULT_PREFERENCES,
      ...readJSON<Partial<Preferences>>(KEY_PREFERENCES, {}),
    });
    hydrated.current = true;
  }, []);
  /* eslint-enable react-hooks/set-state-in-effect */

  // Persist on change (after hydration).
  useEffect(() => {
    if (hydrated.current) writeJSON(KEY_AGENDA, agenda);
  }, [agenda]);
  useEffect(() => {
    if (hydrated.current) writeJSON(KEY_DISMISSED, dismissed);
  }, [dismissed]);
  useEffect(() => {
    if (hydrated.current) writeJSON(KEY_PREFERENCES, preferences);
  }, [preferences]);

  // Apply theme + listen to system preference changes when in `system` mode.
  useEffect(() => {
    if (typeof window === "undefined") return;
    const mql = window.matchMedia("(prefers-color-scheme: dark)");
    applyTheme(preferences.theme, mql.matches);

    if (preferences.theme !== "system") return;
    const onChange = (e: MediaQueryListEvent) => applyTheme("system", e.matches);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, [preferences.theme]);

  // --- Mutators ---
  const addToAgenda = useCallback((event: EventRecord) => {
    setAgenda((items) =>
      items.some((i) => i.event.id === event.id)
        ? items
        : [...items, { event, addedAt: new Date().toISOString() }],
    );
  }, []);

  const removeFromAgenda = useCallback((id: string) => {
    setAgenda((items) => items.filter((i) => i.event.id !== id));
  }, []);

  const hideEvent = useCallback((id: string) => {
    setDismissed((ids) => (ids.includes(id) ? ids : [...ids, id]));
    setLastDismissed(id);
  }, []);

  const unhideEvent = useCallback((id: string) => {
    setDismissed((ids) => ids.filter((d) => d !== id));
    setLastDismissed((last) => (last === id ? null : last));
  }, []);

  const undoLastDismiss = useCallback(() => {
    setLastDismissed((last) => {
      if (last) setDismissed((ids) => ids.filter((d) => d !== last));
      return null;
    });
  }, []);

  const setInterests = useCallback((interests: EventCategory[]) => {
    setPreferences((p) => ({ ...p, interests }));
  }, []);

  const setTheme = useCallback((theme: ThemeMode) => {
    setPreferences((p) => ({ ...p, theme }));
  }, []);

  const setLocation = useCallback(
    (loc: { city: string; lat: number; lon: number; radiusKm: number }) => {
      setPreferences((p) => ({ ...p, ...loc }));
    },
    [],
  );

  const resetPreferences = useCallback(() => {
    setPreferences(DEFAULT_PREFERENCES);
  }, []);

  const value = useMemo<AppStateValue>(
    () => ({
      agenda,
      dismissed,
      lastDismissed,
      preferences,
      addToAgenda,
      removeFromAgenda,
      hideEvent,
      unhideEvent,
      undoLastDismiss,
      setInterests,
      setTheme,
      setLocation,
      resetPreferences,
    }),
    [
      agenda,
      dismissed,
      lastDismissed,
      preferences,
      addToAgenda,
      removeFromAgenda,
      hideEvent,
      unhideEvent,
      undoLastDismiss,
      setInterests,
      setTheme,
      setLocation,
      resetPreferences,
    ],
  );

  return (
    <AppStateContext.Provider value={value}>{children}</AppStateContext.Provider>
  );
}

function useAppState(): AppStateValue {
  const ctx = useContext(AppStateContext);
  if (!ctx) {
    throw new Error("App state hooks must be used within an <AppStateProvider>");
  }
  return ctx;
}

// --- Public hooks (contract) -----------------------------------------------

export function useAgenda(): {
  items: AgendaItem[];
  has: (id: string) => boolean;
  add: (event: EventRecord) => void;
  remove: (id: string) => void;
  count: number;
} {
  const { agenda, addToAgenda, removeFromAgenda } = useAppState();
  const ids = useMemo(() => new Set(agenda.map((i) => i.event.id)), [agenda]);
  return {
    items: agenda,
    has: useCallback((id: string) => ids.has(id), [ids]),
    add: addToAgenda,
    remove: removeFromAgenda,
    count: agenda.length,
  };
}

export function useDismissed(): {
  has: (id: string) => boolean;
  hide: (id: string) => void;
  unhide: (id: string) => void;
  undoLast: () => void;
} {
  const { dismissed, hideEvent, unhideEvent, undoLastDismiss } = useAppState();
  const ids = useMemo(() => new Set(dismissed), [dismissed]);
  return {
    has: useCallback((id: string) => ids.has(id), [ids]),
    hide: hideEvent,
    unhide: unhideEvent,
    undoLast: undoLastDismiss,
  };
}

export function usePreferences(): {
  prefs: Preferences;
  setInterests: (c: EventCategory[]) => void;
  setTheme: (t: ThemeMode) => void;
  setLocation: (loc: {
    city: string;
    lat: number;
    lon: number;
    radiusKm: number;
  }) => void;
  reset: () => void;
} {
  const { preferences, setInterests, setTheme, setLocation, resetPreferences } =
    useAppState();
  return {
    prefs: preferences,
    setInterests,
    setTheme,
    setLocation,
    reset: resetPreferences,
  };
}
