"use client";

import type { EventCategory } from "@/lib/types";
import { useI18n } from "@/i18n/I18nProvider";
import { CategoryChip } from "./CategoryChip";

/**
 * Rich shape of a place card returned by the backend `/places` endpoint. The
 * `lib/api.ts::PlaceCard` interface declares the lowest-common-denominator
 * contract the api layer needs to validate; this is the richer surface the
 * Places UI consumes. Kept structurally compatible with the api type so callers
 * can pass either.
 *
 * MIRRORS `backend/src/eva_api/models/place_card.py::PlaceCard`. Per CLAUDE.md:
 * a place card is a CHARACTERISTIC, NEVER an event — there is intentionally NO
 * date field.
 */
export interface PlaceCardRecord {
  id: string;
  venue_id: string;
  venue: {
    id?: string;
    name: string;
    type?: string | null;
    city?: string | null;
    website?: string | null;
  };
  category: EventCategory;
  vibe: string;
  highlights: string[];
  image_url?: string | null;
  image_attribution?: string | null;
  sources: { name: string; url: string; fetched_at?: string }[];
  generated_at?: string;
  ai_generated: true;
}

/** Category accent token, used by the gradient placeholder when no image is set. */
const CATEGORY_COLOR_VAR: Record<EventCategory, string> = {
  music: "var(--cat-music)",
  theatre: "var(--cat-theatre)",
  nightlife: "var(--cat-nightlife)",
  food_wine: "var(--cat-food_wine)",
  sports: "var(--cat-sports)",
  art: "var(--cat-art)",
  family: "var(--cat-family)",
  civic: "var(--cat-civic)",
  festivals: "var(--cat-festivals)",
  community: "var(--cat-community)",
  conferences: "var(--cat-conferences)",
};

/**
 * Render a single AI place card. Edge-to-edge image (or a category-tinted
 * gradient when none is available), with a permanently-visible "AI-generated"
 * badge in the corner and an info-tooltip explaining how the card was built.
 *
 * Uses a plain `<img>` because `next/image` optimisation is disabled under
 * `output: 'export'`. Mobile-first; consumes existing design tokens.
 */
export function PlaceCard({ card }: { card: PlaceCardRecord }) {
  const { t } = useI18n();
  const initial = card.venue.name.trim().charAt(0).toUpperCase() || "?";
  const accent = CATEGORY_COLOR_VAR[card.category];
  const cityLine =
    card.venue.city && card.venue.type
      ? `${card.venue.type} · ${card.venue.city}`
      : card.venue.city || card.venue.type || null;

  return (
    <article className="flex w-full flex-col overflow-hidden rounded-card bg-surface text-text shadow-elevation-2">
      {/* --- Hero image / category-tinted gradient fallback --------------- */}
      <div className="relative aspect-[4/3] w-full bg-surface-2">
        {card.image_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={card.image_url}
            alt={card.venue.name}
            className="absolute inset-0 h-full w-full object-cover"
            draggable={false}
          />
        ) : (
          <div
            aria-hidden="true"
            className="absolute inset-0 grid place-items-center"
            style={{
              background: `linear-gradient(135deg, ${accent}, var(--accent))`,
            }}
          >
            <span className="font-display text-6xl font-bold text-white/90">
              {initial}
            </span>
          </div>
        )}

        {/* AI-generated badge — always visible (CLAUDE.md: AI flyers/cards must
            be clearly labelled). The info tooltip explains how the card was built. */}
        <div className="absolute right-3 top-3 flex items-center gap-1.5">
          <span
            className="inline-flex items-center gap-1 rounded-pill bg-black/65 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-white backdrop-blur"
            style={{ boxShadow: `inset 0 0 0 1.5px ${accent}` }}
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              width="12"
              height="12"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M5 12a7 7 0 0 1 14 0M12 5v-2m0 18v-2m7-9h2M3 12H5m11-5 1.5-1.5M6.5 17.5 5 19M5 5l1.5 1.5M17.5 17.5 19 19" />
            </svg>
            {t("places.aiBadge")}
          </span>
          <span
            tabIndex={0}
            role="img"
            aria-label="AI-generated based on public mentions"
            title="AI-generated based on public mentions"
            className="grid h-6 w-6 cursor-help place-items-center rounded-pill bg-black/65 text-[11px] font-bold text-white backdrop-blur"
          >
            i
          </span>
        </div>
      </div>

      {/* --- Body -------------------------------------------------------- */}
      <div className="flex flex-col gap-3 p-5">
        <header className="flex flex-col gap-2">
          <h2 className="font-display text-2xl font-bold leading-tight">
            {card.venue.name}
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <CategoryChip category={card.category} />
            {cityLine && (
              <span className="text-xs uppercase tracking-wide text-muted">
                {cityLine}
              </span>
            )}
          </div>
        </header>

        <p className="text-sm text-text">{card.vibe}</p>

        {card.highlights.length > 0 && (
          <ul className="flex flex-col gap-1 text-sm text-muted">
            {card.highlights.map((h, i) => (
              <li key={i} className="flex gap-2">
                <span aria-hidden="true" style={{ color: accent }}>
                  •
                </span>
                <span>{h}</span>
              </li>
            ))}
          </ul>
        )}

        {/* Sources — attribution is mandatory (CLAUDE.md). */}
        <section className="flex flex-col gap-1.5 border-t border-border pt-3">
          <h3 className="text-[11px] font-semibold uppercase tracking-wider text-muted">
            {t("places.publicMentions")}
          </h3>
          <ul className="flex flex-col gap-1">
            {card.sources.map((src, i) => (
              <li key={i}>
                <a
                  href={src.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-xs text-text underline-offset-4 hover:underline"
                >
                  {src.name} →
                </a>
              </li>
            ))}
          </ul>
          {card.image_url && card.image_attribution && (
            <p className="pt-1 text-[11px] text-muted">
              {t("places.imageBy")} {card.image_attribution}
            </p>
          )}
        </section>
      </div>
    </article>
  );
}
