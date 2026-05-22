import Link from "next/link";
import { RootRedirect } from "./RootRedirect";
import { defaultLocale } from "@/i18n/config";

/**
 * Root entry. There is no middleware (static export) and no server to issue an
 * HTTP redirect when served from a static host or the Capacitor `file://`
 * shell. So we ship a robust client-side redirect to the default locale
 * ({@link RootRedirect}); the visible link below is the no-JS / crawler
 * fallback.
 *
 * Adding locales later does not change this default-entry behaviour.
 */
export default function RootPage() {
  return (
    <>
      <RootRedirect />
      <noscript>
        <main style={{ padding: "2rem" }}>
          <Link href={`/${defaultLocale}/`}>Continue to EVA</Link>
        </main>
      </noscript>
    </>
  );
}
