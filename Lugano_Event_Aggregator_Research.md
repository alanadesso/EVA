# Event Aggregator for Lugano — Research & Concept Document

*Working concept: a preference-aware event aggregator that lets anyone — local or tourist — discover what's on like a local, pick what they like by swiping or selecting, and build a personal agenda. Grounded in real events, never invented. Lugano first, then Switzerland, then the world.*

Date: May 2026 · Status: research / pre-build

---

## 1. The concept in one page

The product solves one problem: **events are scattered across dozens of places** — Eventfrog, Ticketcorner, the city's own app, tourism sites, newspaper agendas, and (crucially) Instagram and Telegram channels that never appear in any official calendar. No single place gives you a personalized, trustworthy answer to *"what's on tonight / next weekend that I'd actually like?"*

The answer is an **aggregator with a preference filter in front of it**:

1. **Prefilter, then aggregate.** Rather than ingesting the entire global firehose of events, the system scopes aggregation by location (start: Lugano region) and relevance, and applies the user's preferences early so the index and the experience stay clean and high-signal. Aggregation — not AI cleverness — is the core of the product.
2. **The AI's only job is to narrow and rank**, not to decide. It filters thousands of real events down to a personalized shortlist. It never authors or invents an event.
3. **The user is the chooser.** You swipe or select from the shortlist the events you like. Those drop into **your personal agenda**.
4. **Independent category browse** sits alongside: Music, Theatre, Nightlife, Food & Wine, Sports, Art, Family, Civic/Political, etc., each searchable on its own by date and location.

**Positioning: "Experience events like a local — wherever you are."** The same product serves residents and visitors, but the differentiator is that a tourist sees the *real* local scene (the neighbourhood wine tasting, the club night that only lives on Instagram), not just the postcard attractions. This is the gap no incumbent fills.

---

## 2. Why aggregation is the hard, valuable core

Every competitor is really a *single-source* calendar dressed up as discovery. Eventfrog shows Eventfrog events. Ticketcorner shows ticketed events it sells. The City of Lugano app shows city-curated events. None of them aggregate across the ticketed + free + social-only long tail, and none of them personalize across that combined set. Whoever solves clean cross-source aggregation owns the discovery layer above all of them.

### The fragmentation problem in Lugano (concrete)
A complete picture of "what's on" in Lugano today is spread across at least:

- **Eventfrog** — Switzerland's largest event calendar, free for organizers, with editorial partnerships (CH Media, Tamedia) and a REST API. The single best Swiss aggregation source.
- **Ticketcorner** — the dominant Swiss ticketing platform (handles in the order of 10M+ tickets and 15,000 events per year, including ~60 ski resorts and major sports like HC/FC Lugano).
- **Lugano Eventi / Agenda Lugano** (luganoeventi.ch, agendalugano.ch) — the city's official channel, ~720 city-supported events a year across a network of 2,000+ partners, with its own app and a "For You" page.
- **Tourism & editorial listings** — luganoregion.com, ticino.ch, tio.ch/agenda, laregione.ch/agenda, Corriere del Ticino's agenda.
- **Venues & culture** — LAC (luganolac.ch), MASI, churches/auditoria, Petzi-federated music venues.
- **Social-only** — Instagram and Telegram for nightlife and pop-ups (e.g. the city's clubs and bars), which never reach any structured calendar. This is the highest-value, hardest-to-reach layer and the one that makes "like a local" real.

### Aggregation architecture (prefilter → aggregate → rank → select → agenda)
1. **Scope / prefilter.** Define the active region (Lugano + radius) and the categories the product covers. Pull only what's in scope. This keeps ingestion cheap and the index clean rather than hoarding a global firehose.
2. **Aggregate** from APIs first (Eventfrog, Ticketmaster Discovery, Bandsintown, Songkick), then structured scraping of municipal/tourism/editorial sites with attribution and a delete-on-request policy, then organizer push (a free dashboard so venues send events to you), and finally moderated user submissions. Treat social-only sources cautiously and prefer organizer-pushed content over scraping that breaches platform terms.
3. **Normalize & deduplicate** into one canonical event record (the same concert listed on Eventfrog, Ticketcorner and an Instagram post must collapse to one card). See §6.
4. **Rank** each candidate against the user's preference profile and context (date window, location, time of day).
5. **Present a shortlist**; the user swipes/selects; chosen events form the **agenda** (time-sorted, conflict-flagged, calendar-exportable, shareable).

A practical note on "prefilter then ingest": technically you still fetch from a source before storing it, but the design philosophy is *filtered, scoped aggregation* rather than indiscriminate ingestion — relevance and geography gate what enters the index, and personalization gates what the user sees. This is the right call for a single-city start and keeps storage and LLM/ranking costs low.

### The venue registry and the social-media reality (the heart of the strategy)

The hardest and most valuable layer — the bar, club, or lounge whose "program" lives **only** on Instagram or Facebook and never reaches any calendar — cannot be solved by scraping, and as of 2026 the platforms have closed the legitimate automated routes:

- **Instagram:** the Basic Display API that powered most "show any public feed" widgets was permanently shut down in December 2024. The current Graph API only reads an account that has **authorized your app** (a Business/Creator account); there are no public endpoints to fetch an arbitrary user's posts, and embedding another venue's feed is not possible. Meta states plainly that its APIs are for businesses managing *their own* accounts, not for data aggregation.
- **Facebook:** the Page **Events** edge is now a *restricted* endpoint ("you cannot request access at this time"); reading a Page's events requires a Page access token granted by a Page manager. The old "find public events near a location" approach died with the 2018 privacy lockdown.

This sounds like a wall, but it actually defines the winning play, built on three foundations:

**1. A venue registry.** Curate the city's venues — bars, clubs, concert halls, theatres, lounges — each geocoded to a Google Places `place_id`. Once an event is tied to a venue it **inherits that venue's exact location**, so "identify where things are happening" is solved by the registry, not by parsing addresses out of captions. It also doubles as the canonical key for deduplication.

**2. "Connect your page," not "scrape your page."** The free organizer dashboard offers one-tap **Instagram/Facebook connection** (OAuth). The moment a venue connects, you can legitimately read *its own* posts/events and let the research agent parse them into listings. The incentive is strongest for exactly the venues you most want: a bar with no website gets **free discovery distribution** the instant it connects. Where a venue has a Facebook events page, prefer it — FB events carry structured date/time/location fields, whereas Instagram captions must be parsed. A **manual/community curation** bridge fills the gap until a venue connects: a human records the *facts* (date, time, venue, lineup — not copyrightable), links back to the source, and uses venue-provided or AI-generated imagery rather than lifting photos.

**3. Venue profiling from public third-party sources (no scraping needed).** Even when you have neither a venue's authorization nor tonight's specific lineup, you can legitimately build a **venue profile** — a summary of *what a place usually does* — from public, aggregatable sources: Google Maps category and reviews, Reddit threads, TripAdvisor, press and blog mentions, and the listings where the venue *does* appear (Eventfrog, RA, tourism sites). This yields characterizations like "techno club, busy Fri/Sat," "wine bar with regular tastings," or "indie concerts midweek." Two important uses, and one hard limit:

- *Use 1 — recommendation:* surface the **venue itself** to users whose tastes match ("you like electronic music — this club nearby regularly hosts it; check their page"), with the venue's own links. This is genuinely useful for both locals and tourists and is fully legitimate because it describes a place, not a fabricated event.
- *Use 2 — parsing priors & ranking:* a known jazz bar's posts are more likely jazz events; profiles improve extraction accuracy and ranking.
- *Hard limit:* a venue profile is a **characteristic, never an event.** It must never be converted into a dated listing ("DJ X, Saturday 11pm") that wasn't sourced from a real event. Profiles drive a clearly-labelled "you might want to check this place" suggestion — not a fake event card. This preserves the never-invent-an-event rule below.

### The non-negotiable trust rule
**The system must never display an event that is not in the aggregated index, and every event must link back to its source.** The fastest way to destroy a discovery product is to show a "jazz night" that does not exist. AI is used only for parsing, ranking and (optionally, later) arranging — never for generating event facts.

---

## 3. "Like a local" — the differentiator for both audiences

The same engine serves two needs:

- **Locals** want a fast weekly answer to "what's on that I'd like," including the under-the-radar stuff their friends post on Instagram.
- **Tourists** want to *stop feeling like tourists* — to find the events residents actually go to, not just the headline attractions. Ticino draws roughly 1.55M hotel overnight stays a year (2024, +1.6% on 2023; ~62% Swiss, ~13% German, ~4% Italian visitors), and the festival-heavy summer (LongLake's 300+ mostly-free events over ~18 days, Estival Jazz, Blues to Bop) is the natural launch window.

Serving both with one "like a local" lens is the wedge. It also unlocks two revenue audiences (residents → recurring engagement; tourists → high-intent booking and tourism-board partnerships) from a single product.

**Language is part of "like a local."** The product should support **Italian (primary), German, French and English** from day one. The city's existing app is Italian/English only — a real gap for the large German- and French-speaking visitor base. User-submitted event text stays in its original language with optional machine translation.

---

## 4. Market & feasibility (condensed)

- **Demand is real and growing.** The event-discovery platforms market is estimated at roughly **USD 4.92B in 2024, growing ~10.8% a year to ~USD 12.23B by 2033** (Dataintelo). Switzerland is one of Europe's larger live-music markets.
- **But the graveyard is full of "discovery app" corpses.** IRL, a $1.17B-valued US event-social app, collapsed in 2023 after its board found the vast majority of users were bots, and the SEC later charged its founder with fraud. YPlan raised on the order of $38M and sold to Time Out in 2016 for a small fraction of that. The lesson: discovery apps die from the **cold-start supply problem**, **low purchase frequency / weak retention**, and **thin monetization**.
- **The one clear winner shows the way.** Fever (valued ~$1.8B, acquired DICE in 2025) did not win on a swipe gesture. It won on (a) data-driven prediction, (b) an owned hyper-local media network that gave it cheap user acquisition, and (c) producing its own events. The transferable lessons for Lugano: build an owned local-content/social channel for acquisition, and lean on aggregation + personalization, not a UI gimmick.
- **Swiss tailwinds for getting started:** Innosuisse can fund Swiss-registered start-ups for up to ~70% of an eligible innovation project; Ticino's innovation support adds cantonal money; USI, SUPSI and the Boldbrain Startup Challenge are all in Lugano, and Ticino ranks among Switzerland's stronger innovation regions.

**Verdict:** conditional GO. The opportunity is the aggregation + "like a local" layer, de-risked by Swiss grant funding, an Eventfrog data partnership, and at least one tourism-board contract in year one. Lugano alone cannot fund the business — it is the proving ground for a Swiss-then-international rollout.

---

## 5. Competitive landscape (focused on aggregation & local discovery)

| Player | What it is | Where it's weak (your opening) |
|---|---|---|
| **Eventfrog** (CH) | Largest Swiss calendar + free ticketing; API | A calendar/ticketing tool, not a personalized consumer discovery app; partner, don't fight |
| **Ticketcorner** (CH) | Dominant ticketing; ~10M tickets/yr | Sells its own inventory; no cross-source discovery or personalization |
| **Lugano Eventi** (city) | Official Lugano app, basic "For You" | City-curated only; misses social/long-tail; IT/EN only; not cross-source |
| **Fever** (global) | Curated discovery + owned events + media | Single-language per city; focuses on big metros; ignores small CH cities and free/local long tail |
| **Resident Advisor** | Electronic-music listings, 190+ countries | One vertical only; nothing for theatre/wine/family/civic |
| **Bandsintown / Songkick** | Artist-driven concert discovery; APIs | Music only; good as a *source*, not a competitor |
| **Meetup / Luma / Partiful** | Communities / RSVP / private invites | Not discovery of public local events |
| **Instagram / Telegram** | Where the real local scene lives | No structure, no search, no agenda — the gap you exploit |

The strategic stance: **partner with the calendars and ticketers as data and affiliate sources; out-execute everyone on cross-source aggregation, personalization, the "like a local" angle, and multilingual support.**

---

## 6. Event verticals & independent category search

Cover these as independently browsable categories, each filterable by date and location:

Music/concerts · Theatre & performing arts · Nightlife/clubs · Food & wine (a notably under-served, high-value Ticino vertical: vineyards, "Cantine Aperte") · Festivals · Sports · Art & exhibitions · Community/meetups · Conferences/networking · Family/kids · Civic/political (essentially un-aggregated today).

Under-served and worth prioritizing for Lugano: nightlife beyond electronic music (lives on Instagram), food & wine, family/kids (high parental willingness to act), and civic events (no one aggregates them).

---

## 7. Spam & duplicate prevention for user-submitted events

Allowing user submissions is essential for the social-only long tail, but it invites spam and duplicates. A workable stack (informed by how Eventbrite operates — rules-based filters, ML classifiers, user "report" flagging, and a human-review queue):

- **Verified organizer profiles** (email + phone, optional business-registry check) before publishing.
- **Per-organizer trust score**: clean history → less manual review; new/low-trust → pre-publication moderation (manageable at Lugano's volume).
- **Automatic dedup on submission**: fuzzy-match new entries against the index on title (edit-distance), venue (geocoded place ID as the canonical key), date/time window and performers; if it likely matches an existing event, prompt "is this the same as X? edit instead."
- **Crowd flagging** with auto-unpublish at N reports pending review.
- **Image moderation** (perceptual hashing + a moderation API for unsafe content).
- **Anti-bot** measures — phone/email verification, device fingerprinting, behavioural checks on submission patterns (the explicit lesson from IRL's bot collapse). Never inflate or fake user/engagement numbers.

---

## 8. The cold-start problem (and how to beat it in Lugano)

- **Solve supply first.** Most failed marketplaces die on the supply side. Before any user opens the app, pre-load the index by ingesting Eventfrog + Ticketmaster Discovery + the municipal/tourism/editorial sources, hand-onboarding the top ~30 venues via the "connect your IG/FB page" flow, manually curating the rest, and building **venue profiles** (from Google Maps/Reddit/reviews) so even venues that haven't connected appear as "check this place" suggestions — so day-one density already feels "magical."
- **Pick the smallest self-sustaining network:** roughly *one weekend, central Lugano, students + tourists* — not "all events in all of Ticino."
- **Borrow existing audiences:** USI/SUPSI student associations (~12,000 students), Ticino Turismo and Lugano Region (which already solicit event submissions and want younger reach), and a launch tied to a busy festival window.
- **Build an owned local content channel early** (a "Secret Lugano"-style Instagram in miniature) to copy Fever's cheap-acquisition playbook.
- **Be useful solo:** the app must deliver great recommendations with zero friends installed — discovery utility first, social features later.

---

## 9. Monetization

The aggregator-with-agenda shape monetizes *better* than a pure swipe feed because a user assembling a plan is close to booking. Sequenced by scale:

- **Day one (Lugano):** ticketing affiliate/commission on click-through to Ticketcorner / Eventfrog / Eventbrite / Ticketmaster (typically ~3–10%); plus paid/sponsored placement for organizers in relevant shortlists (clearly labelled, and far more native than banner ads — and made relevant by each user's swipe signal).
- **Year 1–2:** a consumer **premium subscription** (~CHF 3–5/mo) for unlimited agendas, group/trip planning, multi-city agendas, early notifications, calendar sync — viable here because the agenda is a recurring utility; and **B2B SaaS for organizers** (analytics + self-serve promotion, ~CHF 49–199/mo) with a clean attribution story ("you appeared in N agendas, M clicked tickets").
- **Year 2+:** **tourism-board white-label** ("Plan your Ticino weekend," embedded and powered by your engine) — high-ticket, high-trust, and the natural Swiss play; plus adjacent affiliate (restaurants, hotels, experiences) that the agenda format makes feel native rather than bolted-on.

Honest hierarchy: affiliate + boosts carry you early; subscription + organizer SaaS are the real margin; white-label + travel affiliate are the scale play.

---

## 10. Phased rollout (high level)

- **Phase 0 — Validate (months 0–2):** ~30 discovery interviews (residents, organizers, Ticino Turismo / Lugano Region); a hand-curated proof of concept for one weekend; apply to Innosuisse and Boldbrain. Proceed only if discovery is widely seen as broken and several organizers commit to listing.
- **Phase 1 — Lugano (months 3–9):** ship the aggregation pipeline + category browse + preference shortlist + swipe/select-to-agenda + calendar export, in IT/EN (DE/FR fast-follow). Sign the Eventfrog API partnership. Hand-onboard ~50 top venues. Seed demand via USI/SUPSI and a tourism embed. Target ~5,000 local MAU + ~200 listing organizers.
- **Phase 2 — Switzerland (months 10–24):** expand Zürich → Basel → Geneva → Lausanne → Bern, localizing per language region; launch organizer SaaS and the first tourism-board white-label deals. Target ~100k MAU and CHF 0.5–1.5M ARR; raise a seed round on this traction.
- **Phase 3 — International (months 25+):** start with Northern Italy (Milan/Como/Varese — shared language, cross-border traffic) and Southern Germany; avoid head-on competition with Fever in the US/UK by serving mid-sized European cities it underserves.

---

## 11. Key risks & mitigations

| Risk | Mitigation |
|---|---|
| Cold-start supply failure | API ingestion + concierge seeding from day one; pay first organizers to list |
| Lugano too small to fund growth | B2B SaaS + tourism white-label revenue; Swiss grants; expand to all CH within ~18 months |
| Thin data → weak personalization | Graceful degradation ("here's what's on + nearby"); launch in dense festival windows |
| Social (IG/FB) legal exposure | Authorized-only: venue-connected pages via official APIs + manual curation; never scrape unauthorized feeds; profile venues from public third-party sources |
| Fake/bot users (the IRL lesson) | Phone verification; transparent metrics; never inflate numbers |
| Low retention (events are infrequent) | Weekly digest; follow-organizer/artist notifications; calendar integration; group planning |
| Incumbent reaction (Eventfrog/Ticketcorner/Fever) | Position as the discovery layer above ticketing, not a ticketing rival; partner for data |
| Multilingual complexity (IT/DE/FR/EN) | Professional UI translation; auto-translate user content; keep originals |

---

## 12. Open questions to resolve before building

1. **Conversational vs. structured input:** start with structured filters (cheaper, more robust) and add natural-language querying later, or lead with the AI-chat experience as an investor/grant wow-factor?
2. **Manual-curation capacity:** how many venues to hand-curate at launch before the "connect your page" flywheel carries supply — and who does that curation (founder, intern, community)?

*(Resolved — social sourcing: authorized-only. Read venue-connected IG/FB via official APIs, bridge with manual curation of public facts, and profile un-connected venues from public third-party sources for "check this place" suggestions. Never scrape unauthorized feeds, and never turn a venue profile into a fabricated event.)*
2. **Conversational vs. structured input:** start with structured filters (cheaper, more robust) and add natural-language querying later, or lead with the AI-chat experience as an investor/grant wow-factor?
3. **White-label timing:** pursue a Lugano Region / Ticino Turismo white-label early (revenue + credibility) or after the consumer app proves engagement?

---

## Sources & references

Market & failures: Dataintelo, *Event Discovery Platforms Market Research Report 2033*; TechCrunch and Skift coverage of YPlan funding and its sale to Time Out; IMFOUNDER / Slashdot reporting on IRL's shutdown and the SEC fraud charge; Music Ally and Vizologi on Fever's model and the DICE acquisition; Itamar Gilad case study on Fever's experimentation.

Competitors & platforms: Ticketcorner About page and IQ Magazine / PYMNTS on the See Tickets Switzerland consolidation; Eventfrog About / reach pages; Resident Advisor (RA Pro, RA Guide); Bandsintown and Ticketmaster Discovery API documentation; Eventbrite "How Eventbrite Moderates Content" and Community Guidelines; Axios/TechCrunch on Bumble phasing out the swipe (May 2026).

Lugano & Switzerland: City of Lugano 2024 statistical data and LongLake/LAC pages; agendalugano.ch About; luganoregion.com and ticino.ch; Ticino Welcome / HESTA tourism figures; Innosuisse and Swiss Startup Association (Ticino ecosystem) materials.

Data quality: PredictHQ documentation and Software Advice listing on event-data deduplication and enrichment.

*All figures are best-available estimates from secondary sources gathered in May 2026; syndicated market-size reports vary in methodology and should be treated as orders of magnitude, not precise values.*
