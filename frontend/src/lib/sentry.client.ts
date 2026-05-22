/**
 * Client-only Sentry init.
 *
 * Uses `@sentry/browser` (not `@sentry/nextjs`) on purpose: the app is a static export
 * (`output: 'export'`) with no server/edge runtime, so we avoid the Next.js SDK's
 * server/edge config + instrumentation hooks that are incompatible with export. This is
 * a pure browser init, guarded on the public DSN — a no-op when unset.
 */

import * as Sentry from "@sentry/browser";

let sentryReady = false;

export function initSentry(): void {
  if (sentryReady) return;
  if (typeof window === "undefined") return;

  const dsn = process.env.NEXT_PUBLIC_SENTRY_DSN;
  if (!dsn) return;

  Sentry.init({
    dsn,
    environment: process.env.NEXT_PUBLIC_ENVIRONMENT ?? "production",
    tracesSampleRate: 0.1,
  });
  sentryReady = true;
}
