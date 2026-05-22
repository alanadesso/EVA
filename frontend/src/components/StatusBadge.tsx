"use client";

import type { EventStatus } from "@/lib/types";
import { useTranslations } from "@/i18n/I18nProvider";

/**
 * Explicit lifecycle badge. Cancelled / sold-out / postponed are surfaced
 * clearly (never silently dropped). Scheduled events render no badge.
 * Colour is reinforced by the text label.
 */
const STATUS_STYLE: Record<
  Exclude<EventStatus, "scheduled">,
  { bg: string; fg: string }
> = {
  cancelled: { bg: "var(--danger)", fg: "var(--dismiss-foreground)" },
  sold_out: { bg: "var(--text)", fg: "var(--bg)" },
  postponed: { bg: "var(--highlight)", fg: "var(--highlight-foreground)" },
};

export function StatusBadge({ status }: { status: EventStatus }) {
  const t = useTranslations();
  if (status === "scheduled") return null;

  const style = STATUS_STYLE[status];
  return (
    <span
      className="inline-flex items-center rounded-pill px-3 py-1 text-xs font-bold uppercase tracking-wider"
      style={{ backgroundColor: style.bg, color: style.fg }}
    >
      {t(`status.${status}`)}
    </span>
  );
}
