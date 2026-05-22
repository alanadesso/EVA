/**
 * TypeScript mirror of packages/contracts/event.schema.json.
 * JSON keys are snake_case — kept verbatim so we consume the API contract
 * without a translation layer.
 */

export const EVENT_CATEGORIES = [
  "music",
  "theatre",
  "nightlife",
  "food_wine",
  "sports",
  "art",
  "family",
  "civic",
  "festivals",
  "community",
  "conferences",
] as const;

export type EventCategory = (typeof EVENT_CATEGORIES)[number];

export const EVENT_STATUSES = [
  "scheduled",
  "cancelled",
  "sold_out",
  "postponed",
] as const;

export type EventStatus = (typeof EVENT_STATUSES)[number];

export interface EventSource {
  name: string;
  url: string;
  fetched_at?: string;
}

export interface Venue {
  id?: string;
  name: string;
  type?: string | null;
  place_id?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  timezone: string;
  city?: string | null;
  website?: string | null;
  instagram?: string | null;
  facebook?: string | null;
}

export interface EventRecord {
  id: string;
  title: string;
  description?: string | null;
  category: EventCategory;
  starts_at: string; // ISO 8601
  ends_at?: string | null;
  venue: Venue;
  status: EventStatus;
  image_url?: string | null;
  image_is_ai_generated: boolean;
  sources: EventSource[];
}
