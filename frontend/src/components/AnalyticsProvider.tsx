"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { initPostHog, capturePageview } from "@/lib/analytics";
import { initSentry } from "@/lib/sentry.client";

/**
 * Initialises client-only observability (PostHog + Sentry) and captures SPA pageviews.
 *
 * Both inits are guarded on their public env vars (NEXT_PUBLIC_POSTHOG_KEY /
 * NEXT_PUBLIC_SENTRY_DSN) and no-op when unset, so the static-export build runs fine
 * with no config. Mounted in the root layout, wrapping all children.
 */
export function AnalyticsProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname();

  // One-time client init.
  useEffect(() => {
    initSentry();
    initPostHog();
  }, []);

  // Capture a pageview on every client-side route change.
  useEffect(() => {
    if (!pathname) return;
    const url =
      window.location.origin + pathname + window.location.search;
    capturePageview(url);
  }, [pathname]);

  return <>{children}</>;
}
