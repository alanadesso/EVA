import { notFound } from "next/navigation";
import { locales, isLocale } from "@/i18n/config";
import { getMessages } from "@/i18n/messages";
import { I18nProvider } from "@/i18n/I18nProvider";

/**
 * Materialise one static route tree per locale. With `output: 'export'` there is
 * no middleware-based negotiation; locales are explicit segments produced here.
 * Adding IT/DE/FR later = extend `locales` in i18n/config.ts (+ its catalog),
 * with no change to this file.
 */
export function generateStaticParams() {
  return locales.map((locale) => ({ locale }));
}

// Reject any locale not in the set at build time.
export const dynamicParams = false;

export default async function LocaleLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) {
    notFound();
  }

  const messages = getMessages(locale);

  return (
    <I18nProvider locale={locale} messages={messages}>
      {/* lang is set on <html> in the root layout; this wrapper scopes the
          translation context for the whole locale subtree. */}
      <div lang={locale} className="min-h-screen">
        {children}
      </div>
    </I18nProvider>
  );
}
