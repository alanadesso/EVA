/**
 * City presets mirroring `backend/src/eva_api/data/cities.py`. Both sides must keep this
 * list in sync. Used by the Settings location picker, the Map default centre, and the
 * `?city=` query the frontend appends to `/shortlist` and `/places`.
 */

export interface CityPreset {
  id: "lugano" | "basel" | "milano";
  name: string;
  country: string;
  latitude: number;
  longitude: number;
  radiusKm: number;
  timezone: string;
}

export const CITIES: readonly CityPreset[] = [
  {
    id: "lugano",
    name: "Lugano",
    country: "CH",
    latitude: 46.0037,
    longitude: 8.9511,
    radiusKm: 25,
    timezone: "Europe/Zurich",
  },
  {
    id: "basel",
    name: "Basel",
    country: "CH",
    latitude: 47.5596,
    longitude: 7.5886,
    radiusKm: 25,
    timezone: "Europe/Zurich",
  },
  {
    id: "milano",
    name: "Milano",
    country: "IT",
    latitude: 45.4642,
    longitude: 9.1900,
    radiusKm: 30,
    timezone: "Europe/Rome",
  },
] as const;

export type CityId = CityPreset["id"];

export function getCity(id: string | null | undefined): CityPreset | undefined {
  if (!id) return undefined;
  const needle = id.trim().toLowerCase();
  return CITIES.find((c) => c.id === needle);
}

/**
 * Derive a known `CityId` from a stored display name (case-insensitive).
 * The store persists `prefs.city` as the city's name; the backend expects the
 * id slug on `?city=`. Returns `undefined` for unknown/free-text names so the
 * caller can omit the query param (i.e. fall back to the backend default).
 */
export function cityIdFromName(name: string | null | undefined): CityId | undefined {
  if (!name) return undefined;
  const needle = name.trim().toLowerCase();
  const match = CITIES.find((c) => c.name.toLowerCase() === needle);
  return match?.id;
}
