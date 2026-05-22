"use client";

/**
 * Add / Hide actions for an event card outside the swipe deck (Browse, Agenda,
 * etc). Mirrors the deck's analytics: right-swipe == add == "event_liked",
 * left-swipe == dismiss == "event_dismissed". The Add button toggles to a
 * "remove" affordance once the event is in the agenda.
 */

import { useI18n } from "@/i18n/I18nProvider";
import { capture } from "@/lib/analytics";
import { useAgenda, useDismissed } from "@/lib/store/AppStateProvider";
import type { EventRecord } from "@/lib/types";

export function EventActions({ event }: { event: EventRecord }) {
  const { t } = useI18n();
  const agenda = useAgenda();
  const dismissed = useDismissed();

  const added = agenda.has(event.id);

  const onAddToggle = () => {
    if (added) {
      agenda.remove(event.id);
      return;
    }
    agenda.add(event);
    capture("event_liked", { event_id: event.id, category: event.category });
  };

  const onHide = () => {
    dismissed.hide(event.id);
    capture("event_dismissed", { event_id: event.id, category: event.category });
  };

  return (
    <div className="flex items-center gap-3">
      <button
        type="button"
        onClick={onAddToggle}
        aria-pressed={added}
        className="inline-flex items-center gap-2 rounded-pill px-5 py-2.5 text-sm font-bold shadow-elevation-1 transition-transform active:scale-95"
        style={
          added
            ? { backgroundColor: "var(--like)", color: "var(--like-foreground)" }
            : { backgroundColor: "var(--accent)", color: "var(--accent-foreground)" }
        }
      >
        {added ? (
          <>
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="m5 12 5 5L20 7" />
            </svg>
            {t("actions.added")}
          </>
        ) : (
          <>
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 5v14M5 12h14" />
            </svg>
            {t("actions.add")}
          </>
        )}
      </button>

      <button
        type="button"
        onClick={onHide}
        className="inline-flex items-center gap-2 rounded-pill border-2 px-4 py-2.5 text-sm font-bold transition-transform active:scale-95"
        style={{ borderColor: "var(--dismiss)", color: "var(--dismiss)", backgroundColor: "var(--surface)" }}
      >
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" aria-hidden="true">
          <path d="M18 6 6 18M6 6l12 12" />
        </svg>
        {t("actions.hide")}
      </button>
    </div>
  );
}
