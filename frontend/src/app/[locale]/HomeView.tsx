"use client";

import Link from "next/link";
import { useI18n } from "@/i18n/I18nProvider";
import { useAgenda } from "@/lib/store/AppStateProvider";

export function HomeView() {
  const { t, locale } = useI18n();
  const { count } = useAgenda();

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-2xl flex-col justify-center gap-8 px-6 py-12">
      <header className="flex flex-col gap-3">
        <p className="text-sm font-bold uppercase tracking-[0.2em] text-accent">
          {t("home.kicker")}
        </p>
        <h1 className="font-display text-display-sm font-bold sm:text-display">
          {t("app.name")}
        </h1>
        <p className="max-w-prose text-lg text-muted">{t("app.tagline")}</p>
      </header>

      <div className="grid gap-4 sm:grid-cols-2">
        <Link
          href={`/${locale}/browse`}
          className="group flex flex-col gap-3 rounded-card border border-border bg-surface p-6 shadow-elevation-1 transition-transform hover:-translate-y-1"
        >
          <span
            className="grid h-12 w-12 place-items-center rounded-pill"
            style={{ backgroundColor: "var(--surface-2)", color: "var(--accent)" }}
            aria-hidden="true"
          >
            <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <rect x="3" y="4" width="18" height="6" rx="1.5" />
              <rect x="3" y="14" width="18" height="6" rx="1.5" />
            </svg>
          </span>
          <span className="font-display text-xl font-bold">{t("home.browseCta")}</span>
        </Link>

        <Link
          href={`/${locale}/deck`}
          className="group flex flex-col gap-3 rounded-card p-6 shadow-elevation-2 transition-transform hover:-translate-y-1"
          style={{ backgroundColor: "var(--accent)", color: "var(--accent-foreground)" }}
        >
          <span
            className="grid h-12 w-12 place-items-center rounded-pill"
            style={{ backgroundColor: "color-mix(in srgb, var(--accent-foreground) 18%, transparent)" }}
            aria-hidden="true"
          >
            <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <rect x="6" y="3.5" width="12" height="17" rx="2.5" />
              <path d="M9 8h6M9 12h6" />
            </svg>
          </span>
          <span className="font-display text-xl font-bold">{t("home.discoverCta")}</span>
        </Link>

        <Link
          href={`/${locale}/places`}
          className="group sm:col-span-2 flex flex-col gap-2 rounded-card border border-border bg-surface p-6 shadow-elevation-1 transition-transform hover:-translate-y-1"
        >
          <span
            className="grid h-12 w-12 place-items-center rounded-pill"
            style={{ backgroundColor: "var(--surface-2)", color: "var(--accent)" }}
            aria-hidden="true"
          >
            <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M21 10c0 7-9 13-9 13S3 17 3 10a9 9 0 1 1 18 0Z" />
              <circle cx="12" cy="10" r="3" />
            </svg>
          </span>
          <span className="font-display text-xl font-bold">{t("home.placesCta")}</span>
          <span className="text-sm text-muted">{t("home.placesCtaHint")}</span>
        </Link>
      </div>

      <Link
        href={`/${locale}/agenda`}
        className="inline-flex items-center gap-2 self-start text-sm font-semibold text-text underline-offset-4 hover:underline"
      >
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="4" y="5" width="16" height="16" rx="2.5" />
          <path d="M8 3v4M16 3v4M4 10h16" />
        </svg>
        {t("home.agendaCount", { count })}
      </Link>

      <p className="text-sm text-muted">{t("home.disclaimer")}</p>
    </main>
  );
}
