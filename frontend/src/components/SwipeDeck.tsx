"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AnimatePresence,
  motion,
  useMotionValue,
  useReducedMotion,
  useTransform,
  type PanInfo,
} from "framer-motion";
import type { EventRecord } from "@/lib/types";
import { useI18n } from "@/i18n/I18nProvider";
import { capture } from "@/lib/analytics";
import { EventCard } from "./EventCard";

type Decision = "add" | "dismiss";

interface SwipeHistoryEntry {
  event: EventRecord;
  decision: Decision;
}

const SWIPE_DISTANCE_THRESHOLD = 110; // px
const SWIPE_VELOCITY_THRESHOLD = 600; // px/s

/**
 * The discovery deck. Swipe right = add to agenda (like), swipe left = dismiss
 * (negative signal). Buttons are the accessible equivalent of swiping; the last
 * action can be undone. Keyboard: ArrowRight = add, ArrowLeft = dismiss,
 * U / Backspace = undo. Honours prefers-reduced-motion (no fling animation).
 */
export function SwipeDeck({
  events,
  onDecision,
}: {
  events: EventRecord[];
  onDecision?: (event: EventRecord, decision: Decision) => void;
}) {
  const { t } = useI18n();
  const reduceMotion = useReducedMotion();

  // The remaining deck (top card is index `current`).
  const [current, setCurrent] = useState(0);
  const [history, setHistory] = useState<SwipeHistoryEntry[]>([]);
  // A programmatic fling direction for button-driven decisions.
  const [exitX, setExitX] = useState(0);
  const [toast, setToast] = useState<string | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const remaining = events.length - current;
  const topEvent = current < events.length ? events[current] : null;

  const showToast = useCallback((message: string) => {
    setToast(message);
    if (toastTimer.current) clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 2200);
  }, []);

  const commit = useCallback(
    (decision: Decision) => {
      if (!topEvent) return;
      onDecision?.(topEvent, decision);
      // Analytics: no-op when PostHog isn't initialised (no key configured).
      capture(decision === "add" ? "event_liked" : "event_dismissed", {
        event_id: topEvent.id,
        category: topEvent.category,
      });
      setHistory((h) => [...h, { event: topEvent, decision }]);
      setCurrent((c) => c + 1);
      showToast(
        t(decision === "add" ? "a11y.addedToast" : "a11y.dismissedToast", {
          title: topEvent.title,
        }),
      );
    },
    [topEvent, onDecision, showToast, t],
  );

  const handleButton = useCallback(
    (decision: Decision) => {
      setExitX(decision === "add" ? 400 : -400);
      commit(decision);
    },
    [commit],
  );

  const undo = useCallback(() => {
    setHistory((h) => {
      if (h.length === 0) return h;
      setCurrent((c) => Math.max(0, c - 1));
      return h.slice(0, -1);
    });
  }, []);

  // Keyboard support.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") handleButton("add");
      else if (e.key === "ArrowLeft") handleButton("dismiss");
      else if (e.key === "u" || e.key === "U" || e.key === "Backspace") {
        e.preventDefault();
        undo();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [handleButton, undo]);

  useEffect(
    () => () => {
      if (toastTimer.current) clearTimeout(toastTimer.current);
    },
    [],
  );

  return (
    <div className="flex w-full flex-col items-center gap-6">
      {/* Progress (announced to AT). */}
      <p className="sr-only" aria-live="polite">
        {t("a11y.deckProgress", { remaining, total: events.length })}
      </p>

      {/* Card stack. Fixed aspect box keeps layout stable. */}
      <div className="relative h-[34rem] w-full max-w-sm">
        <AnimatePresence initial={false}>
          {topEvent && (
            <TopCard
              key={topEvent.id}
              event={topEvent}
              exitX={exitX}
              reduceMotion={!!reduceMotion}
              onSwiped={commit}
            />
          )}
        </AnimatePresence>

        {/* Peek of the next card behind the top one. */}
        {current + 1 < events.length && (
          <div
            aria-hidden="true"
            className="absolute inset-0 -z-10 translate-y-3 scale-[0.96] overflow-hidden rounded-card bg-surface shadow-elevation-2 opacity-70"
          />
        )}
      </div>

      {/* Action buttons = accessible equivalent of swiping. */}
      <div className="flex items-center gap-4">
        <button
          type="button"
          onClick={() => handleButton("dismiss")}
          disabled={!topEvent}
          className="grid h-16 w-16 place-items-center rounded-pill border-2 text-dismiss shadow-elevation-1 transition-transform active:scale-90 disabled:opacity-40"
          style={{ borderColor: "var(--dismiss)", backgroundColor: "var(--surface)" }}
          aria-label={t("actions.dismiss")}
        >
          <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round">
            <path d="M18 6 6 18M6 6l12 12" />
          </svg>
        </button>

        <button
          type="button"
          onClick={undo}
          disabled={history.length === 0}
          className="grid h-12 w-12 place-items-center rounded-pill border-2 border-border bg-surface text-muted shadow-elevation-1 transition-transform active:scale-90 disabled:opacity-30"
          aria-label={t("actions.undoLast")}
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M3 7v6h6M3 13a9 9 0 1 0 3-7.7L3 8" />
          </svg>
        </button>

        <button
          type="button"
          onClick={() => handleButton("add")}
          disabled={!topEvent}
          className="grid h-16 w-16 place-items-center rounded-pill border-2 text-like shadow-elevation-1 transition-transform active:scale-90 disabled:opacity-40"
          style={{ borderColor: "var(--like)", backgroundColor: "var(--surface)" }}
          aria-label={t("actions.add")}
        >
          <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
            <path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.6l-1-1a5.5 5.5 0 1 0-7.8 7.8l1 1L12 21l7.8-7.6 1-1a5.5 5.5 0 0 0 0-7.8Z" />
          </svg>
        </button>
      </div>

      {/* Toast feedback. */}
      <div className="h-6" aria-live="polite">
        {toast && (
          <span className="rounded-pill bg-text px-4 py-1 text-sm font-medium text-bg">
            {toast}
          </span>
        )}
      </div>
    </div>
  );
}

/**
 * The draggable top card. Spring physics on drag; rotation + like/dismiss tint
 * track the drag offset. When reduced-motion is set, no rotation/tint and the
 * exit is instant.
 */
function TopCard({
  event,
  exitX,
  reduceMotion,
  onSwiped,
}: {
  event: EventRecord;
  exitX: number;
  reduceMotion: boolean;
  onSwiped: (decision: Decision) => void;
}) {
  const x = useMotionValue(0);
  const rotate = useTransform(x, [-220, 0, 220], reduceMotion ? [0, 0, 0] : [-14, 0, 14]);
  const likeOpacity = useTransform(x, [40, 160], [0, 1]);
  const dismissOpacity = useTransform(x, [-40, -160], [0, 1]);

  const handleDragEnd = (_e: unknown, info: PanInfo) => {
    const offset = info.offset.x;
    const velocity = info.velocity.x;
    if (
      offset > SWIPE_DISTANCE_THRESHOLD ||
      velocity > SWIPE_VELOCITY_THRESHOLD
    ) {
      onSwiped("add");
    } else if (
      offset < -SWIPE_DISTANCE_THRESHOLD ||
      velocity < -SWIPE_VELOCITY_THRESHOLD
    ) {
      onSwiped("dismiss");
    }
    // otherwise: spring back to centre (animate handles this on re-render).
  };

  return (
    <motion.div
      className="absolute inset-0 cursor-grab active:cursor-grabbing"
      style={{ x, rotate }}
      drag="x"
      dragSnapToOrigin
      dragElastic={0.4}
      onDragEnd={handleDragEnd}
      initial={{ scale: reduceMotion ? 1 : 0.98, opacity: 0 }}
      animate={{ scale: 1, opacity: 1 }}
      exit={
        reduceMotion
          ? { opacity: 0 }
          : { x: exitX, opacity: 0, transition: { duration: 0.28 } }
      }
      transition={{ type: "spring", stiffness: 320, damping: 30 }}
    >
      {/* Like / dismiss tint overlays driven by drag. */}
      {!reduceMotion && (
        <>
          <motion.div
            className="pointer-events-none absolute inset-0 z-10 rounded-card"
            style={{ opacity: likeOpacity, backgroundColor: "color-mix(in srgb, var(--like) 35%, transparent)" }}
          />
          <motion.div
            className="pointer-events-none absolute inset-0 z-10 rounded-card"
            style={{ opacity: dismissOpacity, backgroundColor: "color-mix(in srgb, var(--dismiss) 35%, transparent)" }}
          />
        </>
      )}
      <EventCard event={event} />
    </motion.div>
  );
}
