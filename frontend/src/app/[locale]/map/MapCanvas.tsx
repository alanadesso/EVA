"use client";

/**
 * The actual Leaflet map. This module imports `leaflet` and `react-leaflet`,
 * both of which touch `window` at import time — so it is ONLY ever loaded via
 * `next/dynamic({ ssr: false })` from MapView. It never runs during static
 * prerender.
 *
 * Tiles: free OpenStreetMap raster tiles. OSM's tile-usage policy requires the
 * attribution stay visible — we keep it on the TileLayer (PoC volume only).
 *
 * MARKER ICON FIX: Leaflet's default marker resolves its PNG paths relative to
 * the CSS, which breaks under bundlers/static export (markers render blank). We
 * sidestep the whole problem by using an accent-coloured `L.divIcon` (pure
 * HTML/CSS, no image asset to resolve), which also matches the EVA design tokens.
 */

import { useCallback } from "react";
import { MapContainer, TileLayer, Marker, Popup, useMap } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useI18n } from "@/i18n/I18nProvider";
import { formatEventWhen } from "@/lib/format";
import { EventActions } from "@/components/EventActions";
import type { PlottableEvent } from "./MapView";

const DEFAULT_ZOOM = 12;

// Accent-coloured pin built from a divIcon — no marker-image asset to resolve,
// so it renders reliably under static export. Uses the design accent token.
const PIN_ICON = L.divIcon({
  className: "", // drop Leaflet's default styling
  html: `<span style="
    display:block;width:18px;height:18px;border-radius:9999px;
    background:var(--accent);border:3px solid var(--surface);
    box-shadow:0 1px 4px rgba(0,0,0,.45);
  "></span>`,
  iconSize: [18, 18],
  iconAnchor: [9, 9],
  popupAnchor: [0, -10],
});

/** Button that recenters the map on Lugano (the user's preference centre). */
function RecenterControl({ center }: { center: [number, number] }) {
  const { t } = useI18n();
  const map = useMap();
  const onRecenter = useCallback(() => {
    map.setView(center, DEFAULT_ZOOM, { animate: true });
  }, [map, center]);

  return (
    <button
      type="button"
      onClick={onRecenter}
      className="absolute right-3 top-3 z-[1000] rounded-pill border-2 border-border bg-surface px-4 py-2 text-xs font-bold text-text shadow-elevation-1 transition-transform active:scale-95"
    >
      {t("map.recenter")}
    </button>
  );
}

export function MapCanvas({
  events,
  center,
}: {
  events: PlottableEvent[];
  center: [number, number];
}) {
  const { t, locale } = useI18n();

  return (
    <div className="relative h-[70vh] overflow-hidden rounded-card border border-border">
      <MapContainer
        center={center}
        zoom={DEFAULT_ZOOM}
        scrollWheelZoom
        className="h-full w-full"
        // Leaflet sets its own bg; ensure it fills the rounded container.
        style={{ height: "100%", width: "100%" }}
      >
        <TileLayer
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution={t("map.attribution")}
        />

        {events.map((event) => {
          const source = event.sources[0];
          return (
            <Marker
              key={event.id}
              position={[event.venue.latitude, event.venue.longitude]}
              icon={PIN_ICON}
            >
              <Popup>
                <div className="min-w-[12rem] space-y-1">
                  <h2 className="font-display text-base font-bold leading-tight text-text">
                    {event.title}
                  </h2>
                  <p className="text-xs text-muted">
                    {formatEventWhen(event, locale)}
                  </p>
                  <p className="text-xs font-semibold text-text">
                    {event.venue.name}
                  </p>

                  {source?.url && (
                    <a
                      href={source.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-block text-xs font-bold text-accent underline"
                    >
                      {t("map.viewSource")}
                    </a>
                  )}

                  <div className="pt-2">
                    <EventActions event={event} />
                  </div>
                </div>
              </Popup>
            </Marker>
          );
        })}

        <RecenterControl center={center} />
      </MapContainer>
    </div>
  );
}
