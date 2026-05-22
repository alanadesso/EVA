"use client";

import Link from "next/link";
import { useI18n } from "@/i18n/I18nProvider";

export function HomeView() {
  const { t, locale } = useI18n();

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-2xl flex-col justify-center gap-8 px-6 py-16">
      <p className="text-sm font-bold uppercase tracking-[0.2em] text-accent">
        {t("home.kicker")}
      </p>

      <h1 className="font-display text-display-sm font-bold sm:text-display">
        {t("home.heading")}
      </h1>

      <p className="max-w-prose text-lg text-muted">{t("home.body")}</p>

      <div>
        <Link
          href={`/${locale}/deck`}
          className="inline-flex items-center gap-2 rounded-pill bg-accent px-7 py-4 text-base font-bold text-accent-foreground shadow-elevation-2 transition-transform hover:-translate-y-0.5 active:translate-y-0"
        >
          {t("home.ctaDeck")}
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
            <path d="M5 12h14M13 6l6 6-6 6" />
          </svg>
        </Link>
      </div>

      <p className="text-sm text-muted">{t("home.disclaimer")}</p>
    </main>
  );
}
