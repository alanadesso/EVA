import type { EventRecord } from "./types";

/**
 * Local fallback shortlist used when the backend is unreachable, so the deck
 * still renders during development and offline. Every record obeys the
 * contract (real-looking source links, explicit status, AI-image flag).
 *
 * NOTE: these are sample/demo records. In production the never-invent-an-event
 * principle means only aggregated, source-linked events are ever shown — this
 * mock is dev scaffolding behind a fetch-failure fallback, not a data source.
 */
export const MOCK_SHORTLIST: EventRecord[] = [
  {
    id: "11111111-1111-4111-8111-111111111111",
    title: "Estival Jazz Lugano",
    description:
      "Open-air jazz under the stars in Piazza della Riforma — free admission, international lineup.",
    category: "music",
    starts_at: "2026-07-10T20:00:00Z",
    ends_at: "2026-07-10T23:30:00Z",
    venue: {
      id: "aaaaaaa1-0000-4000-8000-000000000001",
      name: "Piazza della Riforma",
      type: "square",
      place_id: "ChIJ-demo-riforma",
      latitude: 46.0036,
      longitude: 8.9511,
      timezone: "Europe/Zurich",
      city: "Lugano",
      website: "https://www.estivaljazz.ch",
    },
    status: "scheduled",
    image_url:
      "https://images.unsplash.com/photo-1511192336575-5a79af67a629?w=1200&q=70",
    image_is_ai_generated: false,
    sources: [
      {
        name: "Eventfrog",
        url: "https://eventfrog.ch/en/estival-jazz-lugano",
        fetched_at: "2026-05-21T06:00:00Z",
      },
    ],
  },
  {
    id: "22222222-2222-4222-8222-222222222222",
    title: "Hamlet — LAC Lugano",
    description:
      "A bold restaging of Shakespeare's tragedy by the resident company.",
    category: "theatre",
    starts_at: "2026-06-05T20:30:00Z",
    ends_at: null,
    venue: {
      id: "aaaaaaa1-0000-4000-8000-000000000002",
      name: "LAC Lugano Arte e Cultura",
      type: "theatre",
      place_id: "ChIJ-demo-lac",
      latitude: 46.0008,
      longitude: 8.9543,
      timezone: "Europe/Zurich",
      city: "Lugano",
      website: "https://www.luganolac.ch",
    },
    status: "sold_out",
    image_url:
      "https://images.unsplash.com/photo-1503095396549-807759245b35?w=1200&q=70",
    image_is_ai_generated: false,
    sources: [
      {
        name: "LAC",
        url: "https://www.luganolac.ch/en/hamlet",
        fetched_at: "2026-05-20T09:00:00Z",
      },
    ],
  },
  {
    id: "33333333-3333-4333-8333-333333333333",
    title: "Techno Night: Subsonic",
    description: "Late-night warehouse session with a rotating local lineup.",
    category: "nightlife",
    starts_at: "2026-05-30T23:00:00Z",
    ends_at: "2026-05-31T05:00:00Z",
    venue: {
      id: "aaaaaaa1-0000-4000-8000-000000000003",
      name: "Living Room Club",
      type: "club",
      place_id: "ChIJ-demo-living",
      latitude: 46.0101,
      longitude: 8.9622,
      timezone: "Europe/Zurich",
      city: "Lugano",
      instagram: "livingroomclub",
    },
    status: "scheduled",
    // No usable artwork from source -> AI flyer generated from the record.
    image_url:
      "https://images.unsplash.com/photo-1571266028243-e4733b0f0bb0?w=1200&q=70",
    image_is_ai_generated: true,
    sources: [
      {
        name: "Petzi",
        url: "https://www.petzi.ch/en/events/subsonic-living-room",
        fetched_at: "2026-05-22T05:00:00Z",
      },
    ],
  },
  {
    id: "44444444-4444-4444-8444-444444444444",
    title: "Mercato del Sapore — Food & Wine",
    description:
      "Ticino producers, natural wines, and street food along the lakefront.",
    category: "food_wine",
    starts_at: "2026-06-14T11:00:00Z",
    ends_at: "2026-06-14T19:00:00Z",
    venue: {
      id: "aaaaaaa1-0000-4000-8000-000000000004",
      name: "Lungolago di Lugano",
      type: "promenade",
      place_id: "ChIJ-demo-lungolago",
      latitude: 46.0027,
      longitude: 8.9476,
      timezone: "Europe/Zurich",
      city: "Lugano",
    },
    status: "postponed",
    image_url:
      "https://images.unsplash.com/photo-1510812431401-41d2bd2722f3?w=1200&q=70",
    image_is_ai_generated: false,
    sources: [
      {
        name: "LuganoRegion",
        url: "https://www.luganoregion.com/en/mercato-del-sapore",
        fetched_at: "2026-05-19T12:00:00Z",
      },
    ],
  },
  {
    id: "55555555-5555-4555-8555-555555555555",
    title: "MASI: Contemporary Light",
    description:
      "A new exhibition exploring light and perception across two floors.",
    category: "art",
    starts_at: "2026-05-25T10:00:00Z",
    ends_at: "2026-09-15T18:00:00Z",
    venue: {
      id: "aaaaaaa1-0000-4000-8000-000000000005",
      name: "MASI Lugano",
      type: "museum",
      place_id: "ChIJ-demo-masi",
      latitude: 46.0041,
      longitude: 8.9525,
      timezone: "Europe/Zurich",
      city: "Lugano",
      website: "https://www.masilugano.ch",
    },
    status: "scheduled",
    image_url: null,
    image_is_ai_generated: false,
    sources: [
      {
        name: "MASI",
        url: "https://www.masilugano.ch/en/contemporary-light",
        fetched_at: "2026-05-18T08:00:00Z",
      },
    ],
  },
];
