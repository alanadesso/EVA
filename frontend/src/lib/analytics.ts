/**
 * Client-only analytics helpers (PostHog + Sentry).
 *
 * The app ships as a static export (`output: 'export'`) wrapped in Capacitor, so there
 * is no server runtime: everything here runs in the browser and every init is guarded
 * on its public env var. With the keys unset, all of this is a no-op — the app still
 * builds and runs.
 */

import posthog from "posthog-js";

let posthogReady = false;

/** Initialise PostHog once, only when a key is configured. Safe to call repeatedly. */
export function initPostHog(): void {
  if (posthogReady) return;
  if (typeof window === "undefined") return;

  const key = process.env.NEXT_PUBLIC_POSTHOG_KEY;
  if (!key) return;

  posthog.init(key, {
    api_host: process.env.NEXT_PUBLIC_POSTHOG_HOST ?? "https://eu.i.posthog.com",
    // We capture pageviews manually (client-side route changes in an SPA export).
    capture_pageview: false,
    capture_pageleave: true,
  });
  posthogReady = true;
}

/** Capture an analytics event. No-ops when PostHog isn't initialised (no key). */
export function capture(
  event: string,
  props?: Record<string, unknown>,
): void {
  if (!posthogReady) return;
  posthog.capture(event, props);
}

/** Capture an SPA pageview. No-ops when PostHog isn't initialised. */
export function capturePageview(url: string): void {
  if (!posthogReady) return;
  posthog.capture("$pageview", { $current_url: url });
}
