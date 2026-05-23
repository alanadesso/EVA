"use client";

/**
 * Primary app navigation: a mobile-first bottom tab bar (becomes a centred
 * floating bar at >= md). Every tab is icon + label — never icon-only — for
 * clarity and accessibility. The active tab is derived from the current path.
 */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useI18n } from "@/i18n/I18nProvider";
import { useAgenda } from "@/lib/store/AppStateProvider";
import { defaultLocale, isLocale } from "@/i18n/config";

type IconProps = { className?: string };

function HomeIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M3 10.5 12 3l9 7.5" />
      <path d="M5 9.5V21h14V9.5" />
    </svg>
  );
}
function BrowseIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <rect x="3" y="4" width="18" height="6" rx="1.5" />
      <rect x="3" y="14" width="18" height="6" rx="1.5" />
    </svg>
  );
}
function PlacesIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M12 21s-7-7.2-7-12a7 7 0 1 1 14 0c0 4.8-7 12-7 12Z" />
      <circle cx="12" cy="9.5" r="2.5" />
    </svg>
  );
}
function MapIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <path d="M9 3 3.5 5.2v15.3L9 18.3l6 2.5 5.5-2.2V3.3L15 5.5 9 3Z" />
      <path d="M9 3v15.3M15 5.5v15.3" />
    </svg>
  );
}
function DiscoverIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <rect x="6" y="3.5" width="12" height="17" rx="2.5" />
      <path d="M9 8h6M9 12h6" />
    </svg>
  );
}
function AgendaIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <rect x="4" y="5" width="16" height="16" rx="2.5" />
      <path d="M8 3v4M16 3v4M4 10h16M9 14l2 2 4-4" />
    </svg>
  );
}
function SettingsIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" {...props}>
      <circle cx="12" cy="12" r="3.2" />
      <path d="M12 2.5v3M12 18.5v3M21.5 12h-3M5.5 12h-3M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1M18.4 18.4l-2.1-2.1M7.7 7.7 5.6 5.6" />
    </svg>
  );
}

interface Tab {
  key: string;
  labelKey: string;
  Icon: (p: IconProps) => React.ReactElement;
  /** Path relative to the locale segment ("" = locale root). */
  rel: string;
}

const TABS: Tab[] = [
  { key: "home", labelKey: "nav.home", Icon: HomeIcon, rel: "" },
  { key: "browse", labelKey: "nav.browse", Icon: BrowseIcon, rel: "browse" },
  { key: "places", labelKey: "nav.places", Icon: PlacesIcon, rel: "places" },
  { key: "map", labelKey: "nav.map", Icon: MapIcon, rel: "map" },
  { key: "discover", labelKey: "nav.discover", Icon: DiscoverIcon, rel: "deck" },
  { key: "agenda", labelKey: "nav.agenda", Icon: AgendaIcon, rel: "agenda" },
  { key: "settings", labelKey: "nav.settings", Icon: SettingsIcon, rel: "settings" },
];

export function NavBar() {
  const { t } = useI18n();
  const pathname = usePathname() ?? "/";
  const { count } = useAgenda();

  // Derive the current locale from the first path segment; fall back to default.
  const segments = pathname.split("/").filter(Boolean);
  const locale = segments[0] && isLocale(segments[0]) ? segments[0] : defaultLocale;
  // The path after the locale segment, normalised (no trailing slash).
  const rest = segments.slice(1).join("/");

  const hrefFor = (rel: string) => (rel ? `/${locale}/${rel}` : `/${locale}`);
  const isActive = (rel: string) => rest === rel;

  return (
    <nav
      aria-label={t("app.name")}
      className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-surface/95 backdrop-blur md:inset-x-auto md:bottom-4 md:left-1/2 md:w-auto md:-translate-x-1/2 md:rounded-pill md:border md:shadow-elevation-2"
    >
      <ul className="mx-auto flex max-w-md items-stretch justify-between px-2 pb-[env(safe-area-inset-bottom)] md:max-w-none md:gap-1 md:px-2">
        {TABS.map(({ key, labelKey, Icon, rel }) => {
          const active = isActive(rel);
          const showBadge = key === "agenda" && count > 0;
          return (
            <li key={key} className="flex-1 md:flex-none">
              <Link
                href={hrefFor(rel)}
                aria-current={active ? "page" : undefined}
                className={`relative flex flex-col items-center gap-0.5 rounded-card px-2 py-2 text-xs font-semibold transition-colors md:flex-row md:gap-2 md:rounded-pill md:px-4 ${
                  active ? "text-accent" : "text-muted hover:text-text"
                }`}
              >
                <span className="relative">
                  <Icon />
                  {showBadge && (
                    <span
                      className="absolute -right-2 -top-1 grid h-4 min-w-4 place-items-center rounded-pill bg-accent px-1 text-[0.625rem] font-bold leading-none text-accent-foreground"
                      aria-hidden="true"
                    >
                      {count > 99 ? "99+" : count}
                    </span>
                  )}
                </span>
                <span>{t(labelKey)}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
