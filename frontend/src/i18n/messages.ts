import type { Locale } from "./config";
import en from "../../messages/en.json";
import it from "../../messages/it.json";

/**
 * The canonical message catalog shape is inferred from the English catalog.
 * Every other locale must satisfy the same shape, so adding a locale is a
 * type-checked operation. Non-English catalogs are cast through `Messages` so
 * a partial translation (e.g. stub) still type-checks; missing keys fall back
 * to the key string at runtime via `I18nProvider`.
 */
export type Messages = typeof en;

const catalogs: Record<Locale, Messages> = {
  en,
  it: it as Messages,
};

export function getMessages(locale: Locale): Messages {
  return catalogs[locale] ?? en;
}
