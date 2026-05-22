"use client";

import { useEffect } from "react";
import { defaultLocale } from "@/i18n/config";

/**
 * Client-side redirect to the default locale. Uses location.replace so the bare
 * "/" entry doesn't pollute history. Works under any static host and the
 * Capacitor file:// shell, where no server-issued redirect is available.
 */
export function RootRedirect() {
  useEffect(() => {
    window.location.replace(`/${defaultLocale}/`);
  }, []);

  return null;
}
