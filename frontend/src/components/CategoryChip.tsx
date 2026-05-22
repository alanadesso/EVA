"use client";

import type { JSX } from "react";
import type { EventCategory } from "@/lib/types";
import { useTranslations } from "@/i18n/I18nProvider";

/**
 * A category chip pairs colour + ICON + LABEL. Per the design rules we NEVER
 * rely on colour alone, so every chip carries a distinct glyph and its
 * translated label.
 */

// Map each category to its CSS color token (set in globals.css).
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

// Distinct icon per category. Stroke uses currentColor.
const CATEGORY_ICON: Record<EventCategory, JSX.Element> = {
  music: (
    <path d="M9 18V5l9-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0Zm9-2a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z" />
  ),
  theatre: (
    <path d="M3 5s1.5 2 5 2 5-2 5-2m-10 6s1.5 4 5 4 5-4 5-4M14 5s1.5 2 5 2m-5 4s1.5 4 5 4" />
  ),
  nightlife: <path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8Z" />,
  food_wine: (
    <path d="M8 22h8M12 15v7M7 3h10l-1 6a4 4 0 0 1-8 0L7 3Z" />
  ),
  sports: (
    <path d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-18v18m-9-9h18M5 6c3 2 11 2 14 0M5 18c3-2 11-2 14 0" />
  ),
  art: (
    <path d="M12 21a9 9 0 1 1 0-18c4 0 7 2.5 7 6 0 2.5-2 3.5-4 3.5h-1.5c-1 0-1.5.8-1.5 1.6 0 .6.4 1 .4 1.6 0 1-1 1.7-1.9 1.7ZM7.5 11a1 1 0 1 0 0-2 1 1 0 0 0 0 2Zm4-3a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z" />
  ),
  family: (
    <path d="M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm9 0a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5ZM3 20v-1a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v1m2 0v-1a4 4 0 0 0-3-3.9" />
  ),
  civic: (
    <path d="M3 21h18M5 21V9l7-5 7 5v12M9 21v-6h6v6" />
  ),
  festivals: (
    <path d="M5 21l7-14 7 14M5 21h14M12 7V3m-2 18 2-7 2 7" />
  ),
  community: (
    <path d="M17 20a6 6 0 0 0-10 0M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z" />
  ),
  conferences: (
    <path d="M3 4h18v12H3zM8 20h8M12 16v4M7 8h4m-4 4h7" />
  ),
};

interface CategoryChipProps {
  category: EventCategory;
  /** Solid filled chip (on light surfaces) vs translucent (over imagery). */
  variant?: "solid" | "overlay";
  className?: string;
}

export function CategoryChip({
  category,
  variant = "solid",
  className = "",
}: CategoryChipProps) {
  const t = useTranslations();
  const color = CATEGORY_COLOR_VAR[category];
  const label = t(`category.${category}`);

  const base =
    "inline-flex items-center gap-1.5 rounded-pill px-3 py-1 text-xs font-semibold tracking-wide uppercase";

  const style =
    variant === "overlay"
      ? {
          backgroundColor: "rgba(0,0,0,0.55)",
          color: "#fff",
          // Coloured ring + dot keeps the category readable even on a busy
          // photo — colour reinforced by the icon + label, never alone.
          boxShadow: `inset 0 0 0 1.5px ${color}`,
          backdropFilter: "blur(4px)",
        }
      : {
          backgroundColor: color,
          color: "#fff",
        };

  return (
    <span className={`${base} ${className}`} style={style}>
      <svg
        aria-hidden="true"
        viewBox="0 0 24 24"
        width="14"
        height="14"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {CATEGORY_ICON[category]}
      </svg>
      {label}
    </span>
  );
}
