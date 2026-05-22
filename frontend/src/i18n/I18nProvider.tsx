"use client";

import { createContext, useCallback, useContext, useMemo } from "react";
import type { Locale } from "./config";
import type { Messages } from "./messages";

type Primitive = string | number;

interface I18nContextValue {
  locale: Locale;
  messages: Messages;
  /**
   * Translate a dot-path key, e.g. t("deck.title").
   * Supports {placeholder} interpolation, e.g. t("card.viewSource", { source: "Eventfrog" }).
   */
  t: (key: string, vars?: Record<string, Primitive>) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

function resolve(messages: Messages, key: string): string {
  const value = key
    .split(".")
    .reduce<unknown>(
      (acc, part) =>
        acc && typeof acc === "object"
          ? (acc as Record<string, unknown>)[part]
          : undefined,
      messages,
    );
  return typeof value === "string" ? value : key;
}

function interpolate(template: string, vars?: Record<string, Primitive>): string {
  if (!vars) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in vars ? String(vars[name]) : match,
  );
}

export function I18nProvider({
  locale,
  messages,
  children,
}: {
  locale: Locale;
  messages: Messages;
  children: React.ReactNode;
}) {
  const t = useCallback(
    (key: string, vars?: Record<string, Primitive>) =>
      interpolate(resolve(messages, key), vars),
    [messages],
  );

  const value = useMemo<I18nContextValue>(
    () => ({ locale, messages, t }),
    [locale, messages, t],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    throw new Error("useI18n must be used within an I18nProvider");
  }
  return ctx;
}

/** Convenience hook returning just the translate function. */
export function useTranslations() {
  return useI18n().t;
}
