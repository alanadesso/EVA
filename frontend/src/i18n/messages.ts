import type { Locale } from "./config";
import en from "../../messages/en.json";

/**
 * The canonical message catalog shape is inferred from the English catalog.
 * Every other locale must satisfy the same shape, so adding a locale is a
 * type-checked operation.
 */
export type Messages = typeof en;

const catalogs: Record<Locale, Messages> = {
  en,
};

export function getMessages(locale: Locale): Messages {
  return catalogs[locale] ?? en;
}
