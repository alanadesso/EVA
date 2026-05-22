"use client";

import type { EventRecord } from "@/lib/types";
import { useI18n } from "@/i18n/I18nProvider";
import { formatEventWhen } from "@/lib/format";
import { CategoryChip } from "./CategoryChip";
import { StatusBadge } from "./StatusBadge";

/**
 * The hero event card: edge-to-edge imagery with a gradient scrim for
 * legibility, BIG display-type title, category chip, explicit status, venue +
 * date, a visible source-attribution link, and an AI-generated label when the
 * artwork was synthesised from the record.
 *
 * Uses a plain <img> (Next Image optimization is disabled under static export).
 */
export function EventCard({ event }: { event: EventRecord }) {
  const { t, locale } = useI18n();
  const when = formatEventWhen(event, locale);
  const primarySource = event.sources[0];

  return (
    <article className="relative flex h-full w-full flex-col overflow-hidden rounded-card bg-surface text-text shadow-elevation-3 select-none">
      {/* --- Hero image / fallback --- */}
      <div className="relative flex-1 min-h-0 bg-surface-2">
        {event.image_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={event.image_url}
            alt={event.title}
            className="absolute inset-0 h-full w-full object-cover"
            draggable={false}
          />
        ) : (
          <div
            aria-label={t("card.noImageAlt")}
            role="img"
            className="absolute inset-0 grid place-items-center"
            style={{
              background:
                "linear-gradient(135deg, var(--accent), var(--cat-nightlife))",
            }}
          >
            <span className="px-6 text-center font-display text-2xl font-bold text-white/90">
              {event.title}
            </span>
          </div>
        )}

        {/* Bold gradient scrim for text legibility over photography. */}
        <div
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              "linear-gradient(to top, rgba(0,0,0,0.85) 0%, rgba(0,0,0,0.25) 45%, rgba(0,0,0,0) 70%)",
          }}
        />

        {/* Top row: category chip + status badge. */}
        <div className="absolute inset-x-0 top-0 flex items-start justify-between gap-2 p-4">
          <CategoryChip category={event.category} variant="overlay" />
          <StatusBadge status={event.status} />
        </div>

        {/* AI-generated image label (presentational image only). */}
        {event.image_is_ai_generated && (
          <div className="absolute bottom-4 right-4">
            <span
              title={t("card.aiImageTooltip")}
              className="inline-flex items-center gap-1 rounded-pill bg-black/65 px-2.5 py-1 text-[0.65rem] font-semibold uppercase tracking-wider text-white backdrop-blur"
            >
              <svg
                aria-hidden="true"
                viewBox="0 0 24 24"
                width="12"
                height="12"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="m12 3 1.9 4.6L18.5 9.5 13.9 11.4 12 16l-1.9-4.6L5.5 9.5l4.6-1.9L12 3Z" />
              </svg>
              {t("card.aiImageLabel")}
            </span>
          </div>
        )}

        {/* Title overlaid on the scrim. */}
        <div className="absolute inset-x-0 bottom-0 p-5">
          <h2 className="font-display text-3xl font-bold leading-tight text-white drop-shadow-sm">
            {event.title}
          </h2>
        </div>
      </div>

      {/* --- Meta footer --- */}
      <div className="flex flex-col gap-2 p-5">
        <p className="text-sm font-medium text-text">
          {when}
        </p>
        <p className="text-sm text-muted">
          {t("card.venuePrefix")}{" "}
          <span className="font-semibold text-text">{event.venue.name}</span>
          {event.venue.city ? `, ${event.venue.city}` : ""}
        </p>

        {primarySource && (
          <a
            href={primarySource.url}
            target="_blank"
            rel="noopener noreferrer"
            className="mt-1 inline-flex w-fit items-center gap-1 text-sm font-semibold text-accent underline decoration-2 underline-offset-2"
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              width="14"
              height="14"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M10 14 21 3m0 0h-6m6 0v6M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5" />
            </svg>
            {t("card.viewSource", { source: primarySource.name })}
          </a>
        )}
      </div>
    </article>
  );
}
