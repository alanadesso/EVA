"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useI18n } from "@/i18n/I18nProvider";
import { usePreferences } from "@/lib/store/AppStateProvider";
import { cityIdFromName } from "@/lib/cities";
import { PlaceCard, type PlaceCardRecord } from "@/components/PlaceCard";

/**
 * Places view: a responsive grid of AI-generated venue cards for the user's
 * currently-selected city.
 *
 * The backend `/places` endpoint returns `{ place_cards: PlaceCardRecord[] }`.
 * The `fetchPlaces` helper exported from `lib/api.ts` reads `data.places` (a
 * lowest-common-denominator shape) — to consume the rich PlaceCard envelope we
 * call the endpoint directly here and read `data.place_cards`. On any error,
 * gracefully degrade to an empty list so the page still renders the empty state.
 */
const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function fetchPlaceCards(city?: string): Promise<PlaceCardRecord[]> {
  try {
    const params = new URLSearchParams();
    if (city) params.set("city", city);
    const qs = params.toString();
    const url = `${API_URL}/places${qs ? `?${qs}` : ""}`;
    const res = await fetch(url, { headers: { Accept: "application/json" } });
    if (!res.ok) {
      throw new Error(`Places request failed: ${res.status}`);
    }
    const data = (await res.json()) as unknown;
    if (
      data &&
      typeof data === "object" &&
      Array.isArray((data as { place_cards?: unknown }).place_cards)
    ) {
      return (data as { place_cards: PlaceCardRecord[] }).place_cards;
    }
    return [];
  } catch {
    return [];
  }
}

type LoadState =
  | { phase: "loading" }
  | { phase: "ready"; cards: PlaceCardRecord[] };

export function PlacesView() {
  const { t, locale } = useI18n();
  const { prefs } = usePreferences();
  const [state, setState] = useState<LoadState>({ phase: "loading" });

  // The preferences store persists `city` as the display name (e.g. "Lugano");
  // the backend expects the slug id (e.g. "lugano"). Resolve via the shared
  // helper; `undefined` falls back to the backend's default city.
  const cityId = cityIdFromName(prefs.city);

  useEffect(() => {
    let active = true;
    fetchPlaceCards(cityId).then((cards) => {
      if (!active) return;
      setState({ phase: "ready", cards });
    });
    return () => {
      active = false;
    };
  }, [cityId]);

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-5xl flex-col gap-6 px-5 py-8">
      <header className="flex items-start justify-between gap-3">
        <Link
          href={`/${locale}`}
          className="grid h-10 w-10 place-items-center rounded-pill border-2 border-border bg-surface text-text"
          aria-label={t("app.name")}
        >
          <svg
            viewBox="0 0 24 24"
            width="20"
            height="20"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M19 12H5M11 18l-6-6 6-6" />
          </svg>
        </Link>
        <div className="text-right">
          <h1 className="font-display text-2xl font-bold sm:text-3xl">
            {t("places.title")}
          </h1>
          <p className="max-w-md text-sm text-muted">{t("places.subtitle")}</p>
        </div>
      </header>

      {state.phase === "loading" && (
        <div className="flex flex-1 items-center justify-center py-16">
          <p className="animate-pulse text-muted">{t("places.loading")}</p>
        </div>
      )}

      {state.phase === "ready" && state.cards.length === 0 && (
        <div className="flex flex-1 items-center justify-center py-16 text-center">
          <p className="max-w-md text-muted">{t("places.empty")}</p>
        </div>
      )}

      {state.phase === "ready" && state.cards.length > 0 && (
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {state.cards.map((card) => (
            <PlaceCard key={card.id} card={card} />
          ))}
        </div>
      )}
    </main>
  );
}
