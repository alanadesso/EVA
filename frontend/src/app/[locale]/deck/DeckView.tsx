"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useI18n } from "@/i18n/I18nProvider";
import { fetchShortlist } from "@/lib/api";
import type { EventRecord } from "@/lib/types";
import { SwipeDeck } from "@/components/SwipeDeck";
import { useAgenda, useDismissed } from "@/lib/store/AppStateProvider";

type LoadState =
  | { phase: "loading" }
  | { phase: "ready"; events: EventRecord[]; usedFallback: boolean };

export function DeckView() {
  const { t, locale } = useI18n();
  const [state, setState] = useState<LoadState>({ phase: "loading" });
  const agenda = useAgenda();
  const dismissed = useDismissed();

  // The deck shows only events not already added or dismissed by this user.
  // `agenda.has` / `dismissed.has` are stable per render; we snapshot the
  // shortlist into a deck so already-decided events don't disappear mid-swipe.
  const deckEvents = useMemo(() => {
    if (state.phase !== "ready") return [] as EventRecord[];
    return state.events.filter(
      (e) => !agenda.has(e.id) && !dismissed.has(e.id),
    );
    // Only recompute when the source events change — not on every add/dismiss,
    // so the current card stack stays stable while the user swipes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state]);

  useEffect(() => {
    let active = true;
    fetchShortlist().then((result) => {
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
  }, []);

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-md flex-col px-5 py-8">
      <header className="mb-6 flex items-center justify-between">
        <Link
          href={`/${locale}`}
          className="grid h-10 w-10 place-items-center rounded-pill border-2 border-border bg-surface text-text"
          aria-label={t("app.name")}
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
            <path d="M19 12H5M11 18l-6-6 6-6" />
          </svg>
        </Link>
        <div className="text-right">
          <h1 className="font-display text-xl font-bold">{t("deck.title")}</h1>
          <p className="text-xs text-muted">{t("deck.subtitle")}</p>
        </div>
      </header>

      {state.phase === "loading" && (
        <div className="flex flex-1 items-center justify-center">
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

          {deckEvents.length === 0 ? (
            <div className="flex flex-1 items-center justify-center text-center">
              <p className="max-w-xs text-muted">{t("deck.empty")}</p>
            </div>
          ) : (
            <div className="flex flex-1 items-start justify-center pt-2">
              <SwipeDeck
                events={deckEvents}
                onDecision={(event, decision) => {
                  if (decision === "add") agenda.add(event);
                  else dismissed.hide(event.id);
                }}
              />
            </div>
          )}
        </>
      )}
    </main>
  );
}
