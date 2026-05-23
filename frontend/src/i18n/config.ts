/**
 * i18n configuration for EVA.
 *
 * English-only at launch, but scaffolded so adding IT / DE / FR is a two-step,
 * no-refactor change:
 *   1. add the locale code to `locales` below;
 *   2. add `messages/<locale>.json` (same shape as `messages/en.json`).
 *
 * This is a hand-rolled catalog setup (no next-intl middleware) because the app
 * is a static export (`output: 'export'`) which disables middleware-based locale
 * negotiation. Locales are materialised as a `[locale]` dynamic segment via
 * `generateStaticParams`.
 */

export const locales = ["en", "it"] as const;

export type Locale = (typeof locales)[number];

export const defaultLocale: Locale = "en";

export function isLocale(value: string): value is Locale {
  return (locales as readonly string[]).includes(value);
}
