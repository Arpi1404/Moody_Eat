# MoodyEat — Engineering Handoff

_Written 14 July 2026. Context document for any agent/developer picking up this
project. Read this together with `ROADMAP.md` (marketing plan + product gates)
and `README.md` (setup + env vars)._

---

## 1. What this product is

**MoodyEat** (https://www.moodyeat.in) plans an evening out, wherever you are:
pick an occasion (date / friends / solo / family), a time of day, a budget,
and 1–4 stops — the engine returns a "quest": real Google Places venues,
scheduled with travel legs and time blocks, with ₹ per-person estimates, a
map, and a shareable link/story card. Users can also hand-assemble a quest
at `/create`. Quests can be built anywhere; Hyderabad, Bangalore and
Gurgaon also have six hand-made quests each. The copy never ties the
product to a city or country — it sells quests. IG-native audience, no
signup. (Budgets and price estimates are still in ₹.)

**North-star metric:** shares per completed quest (see `ROADMAP.md`).
Instrumented via Umami.

### Stack & deploys
| Layer | Tech | Deploy |
|---|---|---|
| Frontend | React 19 + TypeScript + Vite 6 + React Router 7 | Vercel, auto-deploys `main` → www.moodyeat.in |
| Backend | FastAPI + Pydantic v2 + httpx (`python:3.13-slim` image) | **Cloud Run**, service `moodyeat-api` (asia-south1) → moodyeat-api-tm4cqfantq-el.a.run.app. **Deployed by hand — pushing `main` does not update it** (see Deploying) |
| Places data | Google Places API (New) `places:searchNearby` + legacy Details for hours/photos | key in the Cloud Run service env |
| Weather | Open-Meteo (free, keyless) | — |
| Analytics | Umami Cloud, free plan (`frontend/src/lib/analytics.ts`; script tag in `frontend/index.html`) | — |
| Errors | Sentry SDK installed, **opt-in**: activates only when `SENTRY_DSN` env is set on the Cloud Run service (not set as of 14 Nov 2026) | — |

### Deploying
- **Frontend:** push `main`. Vercel builds and publishes www.moodyeat.in
  (live about 20 s after the push on 14 Nov 2026).
- **Backend:** not connected to git. From the repo root, with `gcloud`
  signed in to the project:
  ```
  gcloud run deploy moodyeat-api --source backend --region asia-south1
  ```
  It builds `backend/Dockerfile` from the **working tree, not a commit** —
  run `git status --short backend` first. `backend/.gcloudignore` decides
  what is uploaded. The service keeps its env vars and limits (1 CPU,
  512 MB, max 3 instances) and the new revision takes 100% of traffic.
  Takes a few minutes.
- **Service env:** `GOOGLE_PLACES_API_KEY`, `OPENCODE_API_KEY`,
  `ALLOWED_ORIGINS`, `QUEST_STORE_BACKEND=firestore` (Cloud Run's disk is
  wiped between instances, so share links live in Firestore),
  `FEEDBACK_INBOX_KEY_HASH` (the SHA-256 of the feedback inbox key, 64 hex
  characters; unset means the inbox is locked for everyone; see item 24).
- **Order matters when a change spans both.** The frontend is live seconds
  after a push; the backend only when someone runs the deploy. On
  14 Nov 2026 a frontend that sent `location_label` reached a backend that
  ignored it, and quest descriptions showed raw coordinates until the
  backend was deployed. Deploy the backend first when it stays compatible
  with the old frontend (it ignores request fields it doesn't know), then
  push.
- **Checking what is running:** `GET /openapi.json` on the service lists
  the request fields the live revision accepts — free, no Places quota.
  Roll back with `gcloud run services update-traffic moodyeat-api
  --region asia-south1 --to-revisions <revision>=100`.
- **Railway is no longer the backend.** moodyeat-production-f1b5.up.railway.app
  returns 404 as of 14 Nov 2026. Whether the Railway project (and the
  SQLite share-link data on its volume) still exists was not checked.

### Repo map (the parts that matter)
```
backend/
  quest_generator.py        # the engine: scoring, viability, scheduling, weather gating
  quest_store.py            # shared-quest store (short links, view counts): SQLite on /data, or Firestore via QUEST_STORE_BACKEND
  swap_log.py               # which place was swapped for which, and for what occasion (place ids only; same two backends)
  quest_templates.py        # stop-sequence templates per occasion (ordered type fallbacks)
  price_inference.py        # price signal chain + INR band tables
  curated_quests.py         # city registry: 3 cities x 6 hand-authored quests, lookups by name / quest id
  curated/<city>.py         # the quests themselves (hyderabad, bangalore, gurgaon) + builders.py
  scripts/lookup_place.py   # venue name -> ready-to-paste place(...) with real Place ID and hours
  scripts/verify_curated.py # asks Google: every curated stop still open, 4.0+, pin within 500 m
  scripts/export_curated.py # writes frontend/scripts/curated-snapshot.json for the guide pages
  scripts/swap_report.py    # most replaced / most chosen places from the swap log
  models.py                 # Pydantic models incl. QuestGenerationRequest
  routes.py                 # /api/quest/generate, /alternatives, /places/nearby, curated
  services/
    google_places.py        # Places API (New) + legacy fallback (PLACES_USE_NEW_API flag)
    nearby_places_service.py# geocode + fetch + QUALITY FILTERS (type/name denylists)
    weather_service.py      # Open-Meteo rain check (fail-open)
  tests/                    # 61 tests; conftest.py stubs weather so the suite is offline
frontend/src/
  pages/HomePage.tsx        # occasion tiles + builder sheet (when/budget/stops stepper)
  pages/CreateQuestPage.tsx # custom quest builder (/create)
  pages/QuestPage.tsx       # quest view: chips, feedback, share sheet (WhatsApp/PNG/link), shuffle
  pages/QuestCard.tsx       # map + stop cards + swap + reorder
  lib/cities.ts             # the 3 curated cities, nearest-city maths, saved pick, rough visitor position
  lib/questBuild.ts         # SHARED schedule math (mirrors backend travel model) + custom-quest assembly
  lib/questHistory.ts       # recent-places memory for repeat-visitor variety
  lib/budget.ts             # ₹ formatting (incl. "under ₹X" / "Free" clamps)
  lib/questShare.ts         # #q= fragment share encoding (whole Quest object, deflate+base64url)
frontend/scripts/
  generate-guides.mjs       # postbuild: static SEO pages under dist/guides/<city>/ + sitemap + robots
  curated-snapshot.json     # checked-in data for deterministic guide builds
marketing/                  # 6-week launch playbook, captions, reddit post, influencer DM
                            # (assets: dev route /dev/marketing-cards renders curated quests
                            #  into IG story/feed PNGs via the share-card component)
frontend/api/quest-og       # Vercel function: OG preview for crawlers hitting /quest/* (from share-card PR)
frontend/api/geo            # Vercel function: visitor's rough position from Vercel's IP headers
```

---

## 2. What was built in this engagement (commits on `main`)

Chronological; each was tested (backend pytest, frontend build+lint) and
verified in a real browser before push.

1. **`b0b4048` — budget-aware quests.** Root cause of "same suggestions
   regardless of budget": legacy Nearby Search returns no price data for
   Indian places. Migrated to Places API (New) with `priceLevel` +
   `priceRange` (real INR) in the field mask; `PLACES_USE_NEW_API=false`
   env flag instantly reverts to legacy. Added a price-inference chain
   (`google_price_range` → `google_price_level` → type/name heuristics
   like dhaba/tiffin vs lounge/brewery → unknown) with per-source scoring
   confidence. Surfaced ₹ per stop + per-quest totals in API and UI. Added
   `variety_seed` (shuffles only near-tied top candidates). Fixed swap
   `cost_change` (was hardcoded 0). Fixed logging (app telemetry was
   silently dropped — `logging.basicConfig` in `main.py`).

2. **`c38e9e8` — Track 1–3 batch.** Stop-count selector; reorder stops with
   client-side schedule recompute; 👍/👎 plan feedback (`quest_feedback`
   analytics event, one vote per quest via localStorage); Sentry opt-in;
   hours-unknown places became a *last resort* instead of a hard reject;
   both long-standing ESLint errors fixed (lint is clean — keep it that way).

3. **`d0c622e` — day-part selection.** Start time was hardcoded per occasion
   (solo=10am, date=7pm…). `day_part` (morning/afternoon/evening/night →
   10:00/13:00/17:30/20:00) overrides it; opening-hours viability then
   naturally rejects e.g. parks at night. "When?" pills with per-occasion
   defaults.

4. **`5cd1989` — stops stepper replaces duration.** Removed the "How long?"
   input (it stretched dwell times artificially); duration is now an output.
   `stop_count` range 1–4 via a −/+ stepper (1 = "just pick me one place").
   Shortfall notices now compare against the *requested* count.

5. **`ce930d6` — quest quality filters.** Live QA found "Soulmate Pet
   Services" served as a family activity. Type denylist gained
   veterinary_care/pet_store/doctor/…; name denylist gained
   services/institute/academy/classes/clinic/…. Cheap quests hard-reject
   places *known* to be price level ≥3 while cheaper viable options exist
   (kept as last resort otherwise — a stop is never emptied). ₹ display:
   "≈₹1–200" → "under ₹200"; free band → "Free".

6. **`e21dd26` — custom quest builder + WhatsApp sharing.** `/create`:
   search places by category via existing `/api/places/nearby`, add 1–4
   stops, reorder, create. Assembly is fully client-side
   (`lib/questBuild.ts` — extracted the schedule math shared with
   swap/reorder), producing a standard Quest so everything downstream works
   unchanged. Share sheet gained "Share on WhatsApp" (wa.me deep link,
   `share_method: whatsapp`) as the first option.

7. **`16c6d09` — monsoon awareness.** Open-Meteo hourly precipitation
   probability for the quest's 4-hour window; ≥60% drops outdoor-certain
   types (park/zoo/amusement_park) from a stop's fallback chain — only when
   an indoor alternative exists. Quest carries a user-visible
   `weather_note`. Fail-open on any error; results cached 30 min;
   `tests/conftest.py` stubs it so the suite never hits the network.

8. **`7b50333` — repeat-visitor variety + SEO guide pages.**
   `exclude_place_ids` on the generate request (soft exclusion: recently
   seen places lose only while fresh options exist); frontend keeps a
   14-day localStorage history (cap 24) of generated-quest places.
   `postbuild` script renders the 12 curated quests as static HTML at
   `/guides/<slug>/` + hub + `sitemap.xml` + `robots.txt` from the
   checked-in snapshot; Vercel serves static files before the SPA rewrite,
   footer links `/guides/` with a plain `<a>`.

9. **Short links + server-side quest store (Tier 1 #1).** SQLite on the
   Railway volume (`/data/quests.db`; `QUEST_DB_PATH` overrides,
   `backend/.data/` local fallback). `POST /api/quest/store` (content-hash
   deduped, 8-char short id, 100 KB cap, rate-limited) →
   `moodyeat.in/q/<shortid>`; `GET /api/quest/stored/<id>` serves it and
   counts a view (`?count_view=false` for crawlers), `/stats` exposes the
   count — the receiving side of the share loop is finally measured.
   Share sheet now produces short links (WhatsApp/copy), falling back to
   the old `#q=` fragment URL if the store API is down; old fragment links
   keep working. `/api/quest-og` fetches stored quests to render real
   per-quest previews (title + stop route) for `/q/*` crawler hits
   (vercel.json rewrite added). New route `/q/:shortId` in the SPA;
   `shared_quest_opened` analytics event on open.

10. **Creator-named quests + pure-veg filter (Tier 1 #2 and #3).**
    `Quest.created_by` (optional, ≤60 chars): a "Made by" field on `/create`
    titles the quest "Priya's Banjara Hills Quest" and shows a byline on the
    quest page ("✦ made by Priya"), the story card ("Curated by Priya"), and
    the OG preview ("· by Priya") — the influencer program is now self-serve.
    Pure veg shipped here too but was **removed in Nov 2026 (item 11)**.
    Analytics: `custom_quest_created` gains `has_creator_name` (boolean —
    the name itself never goes to analytics).

11. **Search fixes + pure-veg removal (Nov 2026).** Found by running real
    quest generations and reading the candidate pools.
    - **Pure veg removed end to end** (toggle, `pure_veg` request field,
      `veg_note`, `servesVegetarianFood` in the field mask). Google's flag
      is true for biryani/mandi/chicken restaurants, so the filter was
      close to a no-op: a "pure veg" family quest led with a biryani house.
      Dropping the field also takes searchNearby back down from the
      Enterprise + Atmosphere SKU to Enterprise (per Google's SKU table,
      `priceRange` is Enterprise; the veg flag was what raised the tier).
      If it comes back, key it on the `vegetarian_restaurant` type and the
      place name, not the flag. `marketing/captions.md` and
      `marketing/reddit-post.md` still advertise the toggle.
    - **📍 anchors to the device, not the city centre.** The button used to
      fill in the city name ("Hyderabad"), which geocodes to Himayatnagar —
      ~14 km from Gachibowli. It now sends `lat,lng` (rounded to 3 decimals)
      as `location` plus a display-only `location_label` ("Gachibowli,
      Hyderabad") used for the title and narrative, so coordinates never
      reach a title or a shared link. Typing in the field clears the
      coordinates. Privacy page updated to match.
    - **Split opening hours.** `PlaceHours.windows` carries every window of
      the day; the generator checks a slot against the window it falls in.
      Reading only the first window made parks (open mornings + evenings)
      and lunch/dinner restaurants look shut every evening.
    - **Wasted paid calls.** `meal_takeaway` dropped from the friends
      template (it is deny-listed, so its three searches always returned
      nothing); zoo/aquarium probe the widest radius first and skip the
      nearer tiers when it has nothing strong; geocoding is reused within a
      request instead of repeating once per search.
    Still open from that study: match on Google's primary type instead of
    any tag, slot-appropriate types (dessert ≠ bakery), day-part-aware stop
    order, and scoring the first stop on distance from the searched area.
    Also noticed: `deps.py` builds a new `NearbyPlacesService` per request,
    so the 10-minute places cache never survives across requests.

12. **Analytics moved from Plausible to Umami Cloud (Nov 2026).** The
    Plausible trial ended; Umami's free plan includes custom events. Only
    the script tag in `frontend/index.html` and the body of `track()`
    changed, so event names and properties are the same as before. The
    script tag sets three things on purpose:
    - `data-domains` — runs only on `moodyeat.in` / `www.moodyeat.in`, so
      localhost and Vercel preview deployments record nothing.
    - `data-exclude-search` and `data-exclude-hash` — Umami records the
      full URL by default. Fallback share links carry the quest title in
      `?st=` and the whole quest in `#q=`, and `/results?q=` carries the
      typed area, so both are left out. The cost: `utm_*` tags on links
      are not recorded either; referrers still are.
    There is no pre-load queue (Plausible had one). The Umami script sits
    ahead of the app bundle in `index.html` and both are deferred, so it is
    defined first; if it is blocked, `track()` is a no-op.

13. **Places open on Google Maps (Nov 2026).** Tester feedback: there was
    no way to look a suggested place up. Place names are now links to the
    place's Google Maps page (`components/PlaceLink.tsx`, URL built in
    `lib/placeLinks.ts` from the place id — no backend change, no extra
    API cost). Covered: quest stop cards (name and photo), swap-sheet
    alternatives ("View on Google Maps"), build-your-own search results and
    chosen stops, and the legacy `/results` list. Swap cards changed from a
    `<button>` to a wrapper holding a select button plus the link, because
    a link inside a button is invalid HTML. New analytics event
    `place_opened` (place_id, surface: quest | swap | create | results),
    alongside the existing `directions_opened`. Not covered: the static
    `/guides` pages and the map pins.

14. **Location suggestions (Nov 2026).** The "Where?" fields on the home
    sheet and on build-your-own now offer a dropdown of matching places as
    you type (`components/LocationInput.tsx`).
    - Backend: `GET /api/places/autocomplete?q=&session=` (Google Places
      Autocomplete (New); since the multi-city change it leans towards
      the visitor's rough position sent as `&lat=&lng=`, and is not limited
      to a country unless `SUGGEST_REGION_CODE` is set) and
      `GET /api/places/autocomplete/location?place_id=&session=` (Place
      Details, `location` field only). The key stays server-side.
    - Picking a suggestion reuses the 📍 hand-off: the request carries
      `lat,lng` as `location` and the readable name as `location_label`.
      Typing without picking still sends plain text, as before.
    - Cost: each search uses one session token, so the keystroke requests
      are free and the pick is one Place Details Essentials call. Typing
      and not picking is billed per request. Both have a monthly free
      allowance (10,000 on Google's global price list; the India list says
      70,000) — check which list the billing account is on.
    - Suggestions have their own rate limit (120/min per client,
      `SUGGEST_RATE_LIMIT_PER_MINUTE`) so typing cannot use up the one for
      searches. Nothing is cached: Google's terms do not allow it.
    - The dropdown carries the "Google Maps" attribution Google requires.
      If the endpoint fails the field is an ordinary text box.
    - Not covered: the legacy `/plan` page.

15. **First-visit tour (Nov 2026).** `components/WelcomeTour.tsx`,
    flags in `lib/onboarding.ts` (localStorage `moodyeat:tour_seen`,
    `moodyeat:hint_<name>_seen`).
    - Home: a small "New here?" card appears 1.5 s after a first visit. It
      never blocks the page; the "How it works" sheet opens only if
      tapped. Not shown to anyone whose browser already holds a quest, and
      not again after it is dismissed, finished, or a quest is generated.
      Below 768px it sits in the page, as the last thing in the hero
      (fixed above the bottom nav it covered "Build my quest" on shorter
      phones, Dec 2026); from 768px it floats in the bottom-right corner.
    - The sheet is one card on purpose: pick an occasion and an area, get
      a plan, with a "See an example quest" button. It was four cards
      covering every feature, which nobody retained; what a quest lets you
      do is now taught on the quest page instead (below).
    - "How it works" in the footer (`/?tour=1`) reopens it any time.
    - Quest page: Swap is a labelled pill on each stop's photo. On a
      read-only preview it stays tappable and a toast offers to save the
      quest, which unlocks it.
    - Quest page hints (`components/CoachMark.tsx`,
      `hooks/useQuestHints.ts`): one-time bubbles attached to the control
      they explain, one at a time, each gone for good once dismissed or
      once the control is used. Two are left: ticking off stops after
      Start, and Share after a memory is saved. They wait for sheets and
      toasts to clear, and never scroll the page. The five about changing
      a plan, and the "What can I do here?" link that replayed them, gave
      way to the card on the plan (item 45).
    - Analytics: `tour_opened` (source: nudge | link), `tour_closed`
      (completed; `step` was dropped with the extra cards),
      `tour_nudge_dismissed`, `hint_shown`, `hint_dismissed`
      ("Got it"), `hint_followed` (the control was used while its hint was
      showing), each with `hint`.

16. **Three curated cities, quests anywhere (Nov 2026).** The site no
    longer presents itself as Hyderabad-only.
    - **Content.** Six quests per city (2 date, 2 friends, 1 solo, 1
      family) in `backend/curated/{hyderabad,bangalore,gurgaon}.py`.
      Hyderabad went from 12 to 6 and those six were repaired: the old
      place IDs had been resolved by a script that no longer worked, and
      one stop had closed (Farzi Cafe), one pointed at a corporate office
      (Ironhill), two were street addresses, two were rated 3.8, and
      several were scheduled outside opening hours. "Golconda Sunset…" is
      now "Golconda Afternoon…" because the fort shuts at 5. Bangalore and
      Gurgaon are new; the four old Gurgaon placeholders are gone.
    - **Checks.** `tests/test_curated_quests.py` (offline: mix, no repeated
      venue, real `ChIJ…` IDs, stops within 40 km of the centre, schedules
      that add up) and `scripts/verify_curated.py` (online: open, 4.0+,
      pin within 500 m). The verifier and the new `lookup_place.py` use
      Places API (New) — the legacy Details / Find Place endpoints are
      **not enabled** on this project's key.
    - **API.** `GET /api/quests/curated?city=` accepts keys and other
      names (bengaluru, gurugram, secunderabad);
      `GET /api/quests/curated/{id}` returns one quest so a curated link
      opens on any device.
    - **Home page.** City toggle under "We made these for you"
      (`lib/cities.ts`). First city shown: `/?city=<key>` link → the
      visitor's saved pick → the curated city within 40 km of their rough
      position → Hyderabad. Rough position = device location only if the
      site was already allowed (never a prompt on load), else
      `/api/geo` (Vercel IP headers; often a city off on mobile data).
      Delhi and Noida fall to Gurgaon. Visitors known to be elsewhere get
      a "we'll build a quest wherever you are" line. Six cards show as a
      3×2 grid from 900 px; narrower screens keep the swipe row.
    - **Guides.** `/guides/<city>/<slug>/` with a hub per city. The 12 old
      `/guides/<slug>/` addresses are static redirect stubs
      (`LEGACY_REDIRECTS` in `generate-guides.mjs`; the build fails if one
      points at a page that no longer exists). Guide pages now carry the
      same analytics tag as the app, built from index.html's tag minus
      `data-before-send`. Each quest's guide has an "Open this plan" button
      to `/quest/preview/<id>`; events are `guide_plan_opened` (position:
      top | bottom, quest: the quest id) and `guide_build_own_tapped`.
      Titles lead with what people search ("Date idea in <City>: …"). The
      generator takes an optional output folder, and `tests/guides.test.mjs`
      builds into a temp folder.
      A new hand-made quest's guide page goes live with the frontend, but
      its "Open this plan" button needs a backend that already has that
      quest, so deploy the backend first; `test_curated_quests.py` fails
      if the snapshot and the backend's quests differ.
    - **Analytics.** `curated_city_shown` (city, source: link | saved |
      device | ip | default), `curated_city_changed` (city), and
      `curated_quest_tapped` now carries `city`.
    - **Not covered.** Budgets and price bands are ₹-only, so a quest
      built outside India shows no estimate or an INR-shaped one;
      `/api/geo` does nothing in local dev (use `?city=`); the copy in
      each quest was written from general knowledge and checked against
      Google for existence, rating and hours, not walked by a local.

17. **Swap log: our own taste data (Nov 2026).** The engine picks by
    rating, popularity, price and distance and knows nothing about taste. A
    confirmed swap is someone saying "not this place, that one, for this
    kind of outing", so each one is now kept.
    - **What is stored** (`backend/swap_log.py`, collection/table
      `swap_events`): the replaced and the chosen Google place id, the ids
      the swap sheet offered in the order shown, the position of the chosen
      one, occasion, stop category, budget, stop position and count, the
      stop's start time, and who built the quest (`quest_origin`). Place ids
      are the one piece of Places content Google lets us keep indefinitely;
      names and ratings are deliberately not stored.
    - **What is not stored:** quest id, IP address, coordinates, titles,
      creator names, any free text. A test pins the exact field set
      (`test_nothing_about_the_person_or_quest_is_stored`) — adding a field
      should mean changing that test on purpose.
    - **`Quest.origin`** (`generated` | `curated` | `custom`, absent on
      older quests) is new and travels with the quest, so a swap can be read
      as a vote against the engine's pick, an editor's pick, or the
      person's own. The engine, the curated registry and `buildCustomQuest`
      set it. The guide snapshot was not re-exported; the next
      `export_curated` run will add `"origin": "curated"` to each quest.
    - **Sending** (`frontend/src/lib/swapLog.ts`): posted after the swap has
      been applied, nothing waits on it, every failure is ignored. Skipped
      when the browser sends Do Not Track or Global Privacy Control — turn
      DNT on in your own browser to keep your testing out of the data (it
      also keeps you out of Umami). The privacy page says all of this.
    - **Endpoint:** `POST /api/quest/swap-log` → 204. Validates strictly
      (422), caps the body (413), answers 503 if the store fails so the
      loss shows in request metrics. Own rate-limit allowance of 20 a minute
      per client, separate from searches.
    - **Reading it:** `python -m scripts.swap_report [--occasion date]`
      (local SQLite by default; for production set
      `QUEST_STORE_BACKEND=firestore FIRESTORE_PROJECT=<id>` after
      `gcloud auth application-default login`). It prints Google Maps links,
      since only ids are kept.
    - **Deploy order:** the frontend may go first — until the backend is
      deployed its posts get a 404 that is ignored, and nothing is
      collected.
    - **Not done / caveats.** The data is collected, not used: nothing in
      ranking reads it yet. Anyone can post to the endpoint, so before
      these counts change what people are shown they need a guard against
      one source voting many times (the rate limit is per instance and in
      memory). The first option in a list is chosen more for being first —
      `chosen_rank` is there to correct for it. Opening the swap sheet and
      closing it without choosing (a dislike with no replacement) is not
      recorded, and neither is a removed stop, because stops cannot be
      removed yet. The Umami `stop_swapped` event is unchanged.

18. **Change plan, booking links, contact email (Dec 2026).** Frontend
    only; the backend is untouched.
    - **Change plan.** On a quest that was just generated, "More" on the
      plan's card (item 45) opens the planner's questions again (occasion,
      when, budget, stops), already answered the way that quest was made
      (`components/ChangePlanSheet.tsx`). "Update my quest" draws a new
      quest for the same area and opens it; the old one stays one step back
      in the browser's history, and a toast offers "Back to the last one".
      Nothing is searched until the button is pressed, and the button stays
      off until an answer differs. Shown where Shuffle is: only while the
      page still holds the request the quest came from (`state.request`),
      so not on shared links, catalogue quests or build-your-own.
      The home sheet and this one share their fields
      (`components/PlanFields.tsx`) and the request they build
      (`lib/planOptions.ts`, tested in `tests/planOptions.test.mjs`).
      Events `quest_plan_changed` (occasion, budget, `changed`: which
      answers, joined with "+", `source`: sheet, or card for item 45's
      buttons) and `quest_plan_change_empty`.
    - **Booking links.** A restaurant, cafe or bar stop in India shows
      "Book a table or check offers on" Zomato / Swiggy / EazyDiner
      (`lib/bookingLinks.ts`, `tests/bookingLinks.test.mjs`). We only know
      a place by its Google id, and none of the three has a public address
      that opens a place by name (Zomato and EazyDiner ignore search text
      in the address and list the whole city). So each link is a Google
      search for the place's name and area kept to that one site: the
      place's own page comes first when the site lists it. Not affiliate
      links; the Terms page says the offers are theirs. Event
      `booking_opened` (platform, stop_index, category). To link straight
      to a listing we would need each service's own id for a place.
    - **Contact us.** `contact.moodyeat@gmail.com` (`lib/contact.ts`) in
      the footer, at the bottom of the home page on phones (which have no
      footer), and on the Privacy and Terms pages. Event
      `contact_email_tapped` (surface). The phone home page also links
      @moody_eat on the line below; event `contact_instagram_tapped`
      (surface). The footer's Instagram link sends no event.
    - **How it was checked.** Lint, build and `npm test` (109) pass. The
      screens were clicked through at phone and desktop widths against a
      local stand-in server that answers with the catalogue quests, not
      the real engine: `backend/.env` on that machine had no Google key,
      and the live API does not accept a browser on localhost. The request
      Change plan sends is built by the same function as the home sheet's.

19. **Hand-made quests of mixed lengths (Dec 2026).** The catalogue was
    always three stops, and two Gurgaon quests never left one building.
    Eight quests were cut to two stops by dropping the filler or the far
    stop: Locked In on Road 36, Banjara Quiet Hours, HITEC City Game Night,
    Lalbagh Light, Modern Art, Puzzle Room, Sohna Road (now "Jump, Then
    Pizza") and On Ice, Then Lunch (now skating in Ambience Mall, lunch at
    Burma Burma in CyberHub). A dropped place stays as one plain sentence
    at the end of the narrative. "CyberHub, in the Right Order" was removed
    and its id (`20000000-0000-4000-8000-000000000011`) is retired: do not
    reuse it. Gurgaon had seven quests (two dates) until item 20 added a new
    date.
    - Tests: no quest keeps all its stops in one building (read from the
      address), and each city has at least two two-stop quests.
    - Plan pages: `gurgaon/cyberhub-in-the-right-order` forwards to
      `/guides/gurgaon/`, and the old Sohna Road address forwards to the new
      one (`LEGACY_REDIRECTS`). The other addresses are unchanged.
    - Someone who saved a changed quest earlier keeps their saved copy:
      saved quests are stored whole in the browser. The retired quest's
      link (`/quest/<id>`) shows "Quest unavailable" unless the browser
      holds a saved copy.
    - `verify_curated --saved ... --offline` could not cover Mystery Rooms
      (both cities), Chutneys, the gallery and The Only Place, ISKATE or
      Carnatic Cafe: their hours were not in the 28 Nov file.

20. **Gurgaon's third date: "Pottery for Two" (Dec 2026).** Replaces the
    retired CyberHub quest and puts Gurgaon back at eight in the standard
    mix, so the tests' Gurgaon exception is gone. Two stops: the 11am
    session at Potters' Hub (Ireo City Central, Sector 59), then lunch at
    Spezia Bistro (Magnum Global Park, Sector 58), five minutes away by car.
    Id `20000000-0000-4000-8000-000000000024`.
    - Session days and times (Tuesday to Sunday; 11:00 to 12:45; a 2pm
      session Tuesday to Saturday) come from the studio's booking page on
      District and its own posts, read on 12 Dec 2026. They are not on
      Google, so `verify_curated` cannot tell when they change: re-read the
      booking page when re-checking this quest.
    - There are no sessions on Mondays, but the studio is open on Mondays on
      Google, so the quest declares no `closed_days` (the hours check would
      call a declared Monday wrong). The stop note and the intro say which
      days work. A visitor is not shown "Not on Mondays" for this quest.
    - Both places were looked up once with Text Search on 12 Dec 2026 (two
      billed calls). The answers are in
      `backend/.data/gurgaon-date-2026-12-12/` (not in git);
      `catalogue_places.json` there is the 28 Nov file plus these two, for
      `verify_curated --saved ... --offline`.
    - The catalogue keeps prices out of its copy. On 12 Dec 2026 the
      session was ₹799 a person on District (glazing and firing extra) and
      Zomato put lunch at about ₹2,500 for two: about ₹2,050 a head, just
      over the ₹2,000 where the app's own tiers turn to splurge
      (`costTierFromTotal`), so the quest is marked splurge.
    - "About ten on foot" in the intro is OpenStreetMap's walking route
      (670 m); by car it is 1.3 km. Nobody has walked it. The menu words
      (pizza, pasta, sushi, Asian) are Zomato's cuisine tags for the place.

21. **Quest feedback: five faces and a message (Dec 2026).** Replaces the
    👍/👎 at the foot of a quest, whose vote only reached Umami and so was
    lost to an ad blocker or Do Not Track while the visitor was still told
    thanks. This is PR 1 of 3 (reading it is item 24, the journal is item 25).
    - **What the visitor sees.** "How's this plan?" with five faces
      (`lib/ratingFaces.ts`, shared with the journal). A tap saves at once;
      a box then appears ("What was off?" for 1 to 3, "What did you like?"
      for 4 and 5) with Send. The status line says thanks only after the
      server has confirmed, and offers "Try again" if it did not. The rating
      can be changed any time; typed words leave the browser only when Send
      is pressed. Not shown on a quest the visitor built themselves
      (`origin === 'custom'`) unless it was opened from `/q/<shortId>`.
      Code: `components/QuestFeedback.tsx`, `lib/questFeedback.ts` (payload,
      storage, one-request-at-a-time sender; tested in
      `tests/questFeedback.test.mjs`).
    - **Stored** (`backend/feedback_store.py`, collection/table
      `quest_feedback`, same backend switch as the swap log): `v`,
      `feedback_id`, `created_at`, `updated_at`, `rating` (1 to 5),
      `message` (tidied, at most 500 characters), `quest_id`, `occasion`,
      `budget`, `quest_origin`, `place_ids` (stop order, at most 10), and since
      item 25 `visited` (bool, false unless the post came from the journal;
      `v` is 2).
      **Not stored:** IP address, title, place names, notes, coordinates,
      creator name. The tests pin the exact field set.
    - **One record per `feedback_id`.** The browser makes the id and sends
      the whole state again with it when the rating changes or a message is
      added; each post replaces the last and keeps the first `created_at`.
      The browser remembers what the server last confirmed under
      `moodyeat:quest_feedback_<quest id>`. Old `moodyeat:feedback_<id>`
      votes never reached our server and are ignored: those visitors see a
      fresh card.
    - **Endpoint.** `POST /api/quest/feedback`, 204. 413 over 8,000 bytes,
      422 invalid, 503 if the store fails (the visitor sees that, unlike the
      swap log). Own rate-limit bucket: 20 a minute and 60 an hour per
      caller. The message is never logged (only the error class), and
      `main.py` sets `max_request_body_size="never"` for Sentry so a failed
      save does not attach the message to an error report.
    - **Reading it.** The private page `/inbox` (item 24) is the comfortable
      way. For a quick look from the terminal,
      `cd backend && python -m scripts.feedback_report`
      (total, count per rating, average, then entries newest first with a
      Google Maps link per place id; `--low` for ratings 1 and 2, `--top N`,
      default 20). For production add `QUEST_STORE_BACKEND=firestore
      FIRESTORE_PROJECT=<project-id>` after `gcloud auth
      application-default login`, or open the `quest_feedback` collection in
      the Firestore viewer in the Google Cloud console.
    - **Deploy order: the backend must go first.** Until it is live the
      endpoint answers 404, and the card tells every visitor their rating
      didn't send.
    - **Caveats.** Anyone can post to the endpoint, so the numbers are not
      yet safe to use in ranking, and nothing reads them there. The team's
      own ratings are recorded even with Do Not Track on (the person chose to
      send it; the Privacy page says so), so they will be in the data. The
      first request of a card that timed out after the server had in fact
      kept it can leave two records if the page is then reloaded (a new id is
      made). Messages are free text from strangers: the report prints them
      through `tidy_text`, but read them as untrusted.
    - **How it was checked.** Clicked through in a browser at 320, 375 and
      1280 px against a local backend with no Google key and a throwaway
      SQLite file: save, change, unsent draft, server down then "Try again",
      reload, a self-built quest, its `/q/` link, Do Not Track. Firestore
      itself was only tested through a stand-in.

22. **Gurgaon's badminton night: "Loser Buys the Momos" (Dec 2026).** A
    reader of our r/gurgaon post asked for "Galleria" and "sports like
    badminton, pickle ball, tt"; the catalogue had neither. Four friends,
    an hour of badminton at Ultrex (Sector 41) from 7pm, then dinner at
    Jalsa in Galleria Market. Id `20000000-0000-4000-8000-000000000025`.
    Gurgaon now has nine quests.
    - The rule is now "at least eight per city", with the same minimum mix
      (three date, three friends, one solo, one family), so a good new quest
      does not have to push out one whose link has already been shared.
    - Where the facts came from: pay-and-play hours, the one-hour slot and
      six to a court are from the club's own badminton page; the booking
      route is its District listing; dish names are from the menu on
      Jalsa's District listing; ratings, hours and positions are from
      Google, read 15 Dec 2026.
    - Caveats: nobody on the team has been to either place. Table tennis by
      the hour is not confirmed, so the note only says the hall exists. The
      15 minute drive is an estimate (4.6 km by road, about 8 minutes on
      empty roads). Marked mid because a shared court plus dinner comes to
      roughly ₹1,400 a head. Pickleball is a sentence in the intro, not a
      stop, because that place has one listing with few reviews.

23. **"Sports": a court in any quest (Dec 2026).** From the same reader as
    item 22. A **Sports** option in the Swap and Add sheets, and on the
    by-hand builder, finds badminton, pickleball and table tennis courts.
    - Google has no type for any of the three, so this is the one kind found
      by a phrase: one Text Search and no nearby search. `sports_complex` is
      only the key for that phrase (`_PHRASE_SEARCHES` in
      `nearby_places_service.py`); we never search by that type. It shares
      the 1,000 a day Text Search cap with search by name.
    - It looks 5 km out, not 3: courts are fewer than cafes. On answers saved
      15 Dec 2026 that keeps 7 of 20 around Galleria and 8 of 20 around
      Jubilee Hills. The usual rules at 3 km kept 2 and 4.
    - The type denylist does not apply to courts, because Google files real
      ones under gym, school, finance or store. A place needs a court type
      instead (`COURT_TYPES`), and its first type must not be a shop, gym or
      school. Search by name lets courts past the denylist too: "Ultrex" used
      to find nothing.
    - Left out on purpose: academies, and places under 40 reviews. In Swap
      and Add, a park or a pool that also has a court is offered last. The
      by-hand page lists by popularity, so there it can come second.
    - A court shows Google's price or none (`price_signal`). Our own guesses
      are about food and drink: a "Pickleball Lounge" got a lounge bar's price.
    - Every court says "call ahead to book a court". Google does not say if
      one is free, what it costs, if it is members only, or which of the three
      games it has. For that reason the automatic builder never picks one.

24. **The feedback inbox, `/inbox` (Dec 2026).** A private page where the
    founders read the feedback from item 21 on a phone or laptop: newest
    first, the average, "Low ratings" and (since item 25) "After going"
    filters, links to the places, and a delete button. PR 2 of 3. No
    notifications, replies, export, editing or use in ranking.
    - **Access.** One inbox, one key, shared by the two founders. The link is
      `https://www.moodyeat.in/inbox#k=<key>`; there are no accounts or
      passwords. The server holds only the key's SHA-256, in
      `FEEDBACK_INBOX_KEY_HASH` (anything that is not 64 hex characters
      counts as unset, and an unset hash lets nobody in, an empty key
      included). Every wrong, missing or malformed key gets the same 401
      `bad_key`. Nothing public links to `/inbox`; the page is `noindex` and
      sends no referrer (`frontend/vercel.json`).
    - **Making or replacing the link.** `cd backend && python -m
      scripts.feedback_key` makes a key, prints the link once, and prints the
      `gcloud run services update moodyeat-api --region asia-south1
      --update-env-vars FEEDBACK_INBOX_KEY_HASH=<hash>` that makes it live
      (and the `FEEDBACK_INBOX_KEY_HASH=<hash>` line for a local
      `backend/.env`). It runs nothing and stores nothing: the link cannot be
      shown again, so send it to the other founder privately and keep a copy
      in a password manager. Running the command again with a new key
      replaces the link; the old one stops working as soon as the new
      revision is serving, and the pages that had it say so and forget it.
    - **Endpoints** (`backend/feedback_routes.py`; every answer, the 401
      included, carries `Cache-Control: no-store`). `GET /api/feedback/inbox`
      returns the newest 500 entries with `total`, `average`, `by_rating`,
      `with_message` and `more` (true when there was more than 500; the
      summary covers the entries returned). Each entry has the rating, the
      message, when, the occasion, budget and origin, the quest id, and the
      places by Google place id. The title and place names come from our own
      catalogue when the quest is one of ours (a place swapped in has no
      name; other quests have none), so **nothing here calls Google.**
      `DELETE /api/feedback/inbox/{feedback_id}` answers 204, also when the
      entry was already gone. A store failure is a 503 that logs only the
      error class. The store is asked for only 501 records
      (`feedback_store.load_feedback(limit)`), so a flooded collection cannot
      make the page read everything.
    - **Limits.** Paths under `/api/feedback/` have their own bucket, 60 a
      minute per caller. Wrong keys are counted for the inbox on its own,
      like creator keys: the 11th in ten minutes is told to wait (429
      `too_many`) while the right key still works. `POST /api/quest/feedback`
      keeps its own bucket.
    - **Keeping it out of analytics.** The team opening the inbox must not
      count as a visitor. The inline script in `index.html` defines
      `window.__moodyeatBeforeSend`, and the tracker tag names it in
      `data-before-send`. The tracker (`public/site-events.js`, unedited)
      calls it for every event it is about to send (page views, custom
      events, performance and error reports alike); returning nothing drops
      the event. It drops any whose URL path is `/inbox`, with or without a
      trailing slash, and returns everything else untouched. It never
      throws. The inbox page makes no `track()` calls. The same script moves
      the key out of the address bar for `/inbox` (own storage names,
      `moodyeat:inbox_key` and `moodyeat:inbox_key_new`), as it does for
      `/manage`. Both go through `lib/privateKey.ts`.
    - **What the page does.** Opens with the key from the link, keeps it on
      that device if the server accepts it, and forgets it only when the
      server says it is dead, never because the phone was offline. "Forget
      this link on this device" is at the bottom. Messages are shown as
      plain text, never as HTML or links.
    - **Deploy order: backend first, then the website, then the key.**
      Deploy the backend; push the frontend; then run the key script and its
      `gcloud` command. Until that last step the inbox is locked for
      everyone, which is the safe state.
    - **Caveats.** Anyone holding the link can read and delete feedback, so
      treat it like a password and replace it if it leaks. Deleting cannot be
      undone: there is no trash. The key sits in the address of the link
      until the page opens, so it can end up in a chat history or in a
      browser's synced history: send it where you would send a password. The
      two founders share one key, so if one device is lost, the link must be
      replaced for both. A record the store holds without a valid rating is
      left out of the page. Firestore leaves out records that have no
      `created_at`, which the app never writes.
      Following a link from the inbox to one of our own quest pages in the
      same tab is an ordinary page view and is counted, unless that browser
      sends Do Not Track.
    - **How it was checked.** Offline tests (`backend/tests/
      test_feedback_inbox.py` against SQLite and a stand-in Firestore;
      `frontend/tests/inbox*.test.mjs`, `privateKey.test.mjs`), then in a
      browser against a local backend with no Google key, at 320, 375 and
      1280 px: opening the link, the filter, delete and keep, a replaced link
      over a working one, the server stopped and started again, eleven wrong
      keys, the empty page, and a creator's `/manage` link. The real tracker
      file, with its network calls caught, sent nothing from `/inbox` and one
      view for the next page. Not checked: real Firestore, a physical phone.

25. **Rating after an outing, from the journal (Dec 2026).** When someone
    taps Start, goes, and taps "Mark as done", the memory sheet has an
    unticked box, "Also send this to MoodyEat". Ticked, the rating and the
    one-line note also go to us, marked `visited`, and `/inbox` shows them
    with an "After going" tag and its own filter. PR 3 of 3.
    - **What is sent.** The same post as item 21 (rating, the note as the
      message, quest id, occasion, budget, origin, place ids) plus
      `visited: true`, built by `visitFeedbackPayload` in
      `lib/questFeedback.ts`. **Never** photos, the memory's title, place
      names or coordinates; the tests pin the key set. It has its own new
      feedback id, so it never touches the "How's this plan?" card's id,
      stored state or rating. Sent for every kind of quest, including ones
      the person built.
    - **Two rules about the journal.** (1) The journal stays on the device:
      nothing is sent unless the box is ticked for that memory, and the box
      starts unticked every time (no remembered choice). (2) Saving comes
      first and never depends on sending: if saving fails (storage full),
      nothing is sent. Edit mode has no box.
    - **Toasts** (`QuestPage.handleSaveMemory`, logic in
      `sendVisitFeedback`): unticked is unchanged ("Memory saved."). Ticked:
      "Memory saved. Sending your rating..." until the server answers, then
      "Memory saved. Rating received, thanks!" or, for about ten
      seconds, "Memory saved, but your rating didn't reach us." with "Try
      again". Success is never said before the server has confirmed. The
      quest as it was when saved is what is sent, and the request carries on
      if the page is left. A late thanks gives way to a newer toast; a late
      failure is always shown.
    - **Retry** posts the same payload and id, and a repeat replaces the
      record, so it cannot make two entries.
    - **In the browser's journal.** The entry gets `sentToTeam: true`, meaning
      "they chose to send it". It is not removed after a failure, since a
      lost answer does not prove we hold nothing. Deleting such a memory says
      "This doesn't remove what you sent to MoodyEat." with an "Ask us to
      remove it" email link; editing one says changes stay on the device.
      Deleting does not delete the inbox entry: remove it in `/inbox` when
      asked.
    - **Backend.** `QuestFeedback.visited` is a strict bool, default false
      (`"true"`, 1 and null get a 422). `SCHEMA_VERSION` is 2. Older records
      have no field and read as false everywhere; an older SQLite table gains
      the column (default 0) when first opened, safe under two threads.
      `/api/feedback/inbox` entries have `visited` and the summary has a
      `visited` count; `scripts.feedback_report` marks "after going" and
      counts them. Analytics: `quest_visit_feedback` (quest_id, rating,
      with_note), on confirmation only, never the words.
    - **Privacy page** now says the journal stays in the browser except for
      this box, that photos are never sent, and that deleting on the device
      does not delete what was sent.
    - **Deploy order: backend first.** The older backend accepts the post but
      drops `visited`, so those ratings would look like ordinary ones.
    - **Caveats.** "After going" is what the person says; we do not check
      it. Only people who tap Start and then Mark as done ever see the box.
      Someone can count twice, once for the plan (item 21) and once for the
      outing. Someone who leaves the page before a failed send is reported is
      not told.
    - **How it was checked.** Offline tests on both stores, then in a browser
      against a local backend with no Google key, at 320 and 1280 px:
      unticked (nothing sent), ticked with a photo (only the rating and note
      sent), a failed send under a newer toast, "Try again" (same id), full
      storage (nothing sent), leaving the page mid-send, the journal's edit
      and delete texts, the keyboard, and a database from before `visited`.
      Not checked: real Firestore, a physical phone.

26. **"Similar" works on every stop (Dec 2026).** On four ready-made quests
    (both Mystery Rooms, ISKATE, Potters' Hub) tapping Swap opened on "No
    nearby-search category is available for 'activity' stops." and Try again
    could never work. A place added by name could do the same.
    - `_stop_category_for_places` in `routes.py` now always has an answer.
      Google's word for escape rooms, arcades and trampoline parks is
      `amusement_center`, and we never searched for it. It is now the search
      for every type in `PLAY_TYPES` (`models.py`) that has none of its own,
      and for an activity nothing else describes. Any other stop falls back
      to sights.
    - What Google says a place mainly is decides first. Its other tags come in
      a different order from one search to the next, and nearly every arcade
      also carries the sports tags, so play is tried before courts.
    - A pottery studio is offered arcades and bowling, not studios: of the 20
      Google lists within 5 km of Potters' Hub, two have 40 reviews.
    - Soft play centres are left out unless the quest is a family one
      (`for_small_children` in `quest_templates.py`). Google's
      `indoor_playground` does not settle it alone: arcades with bowling lanes
      carry it too.
    - An `amusement_center` needs 4.0 stars and 150 reviews, not the usual 3.5
      and 40. On answers saved for five areas that drops eight places, among
      them a wedding venue, a rainwater harvesting park and two children's
      play places. It loses one good gaming cafe.
    - Like courts, places to play show Google's price or none
      (`price_signal`). A bowling alley with a food court used to get a
      food-court price.
    - The by-hand page knows the same list (`PLAY_TYPES` in `questBuild.ts`,
      checked against `models.py` by a test). An escape room picked by name is
      now an hour's activity, not a half-hour "Spot", and a laser tag hall is
      no longer told to "Call ahead to book a court", which item 23 caused.
    - Swapping a first stop no longer says "from the previous stop".
    - Cost: these stops used to fail before any Google call. Swap there now
      costs what it does everywhere: one search (item 27), and two calls for
      each photo.

27. **No lookup of a position we already have (Dec 2026).** Every Swap
    and Add asked Google to geocode the stop's own `lat,lng` before searching
    around it. So did a quest for a picked area or the 📍 button. Nothing read
    the answer.
    - `resolve_location` in `nearby_places_service.py` now takes a bare
      `lat,lng` as it is, with an empty name and no call. `named=True` asks
      Google as before. Only the two build-your-own searches pass it, because
      that page shows the name. Remembered answers are kept apart by it.
    - Calls: a Swap or Add is one Google call instead of two, and two for
      each photo. A quest for a picked area is one call fewer; one for typed
      words is the same. From 11 to 18 Dec 2026 we made 134 lookups: 48 for
      Swap and Add, and about 25 for quests in a picked area.
    - Money: little. The lookup is the cheap one. Google's India list on 18
      Dec 2026 has it at $1.50 per 1,000 after 70,000 free a month, and our
      search at $10.50 after 7,000. What it does free up is our own cap of
      1,000 lookups a day, which quests for typed areas depend on.
    - Time: the lookup took 192 ms of a median 685 ms Swap that week, and
      about half a second one time in ten.
    - Searches now start from the exact spot. Google's answer was its nearest
      known address, so distances and the last few options can differ a little
      from before.
    - A spot with no known address used to fail and now works.
    - Still open: typed words that Google does not know are looked up again
      for every search. One such quest took 40 lookups and 8 seconds to say
      that nothing was found.

28. **The site can be installed on a phone (Dec 2026).** A browser can add
    MoodyEat to the home screen, where it opens without the browser's own
    bars. The Android app would be built on this.
    - `public/manifest.webmanifest` holds the name, colours and icons. The
      icons (`public/icons/`) are the header logo; `favicon.svg` was still
      the stock logo of Vite, the build tool. The guide pages link both.
    - `public/sw.js` shows `public/offline.html` when a page cannot be
      reached and stores nothing else, because Google does not allow its
      place data to be kept. So saved quests do not open offline.
    - Changing `offline.html`: raise the number in `CACHE` in `sw.js`.
    - Switching it off: take the `register` call out of `main.tsx` and ship
      this as `sw.js`. Each browser picks it up the next time it opens a
      page. Deleting the file is not enough: the catch-all rewrite answers
      with the home page, and browsers then keep the copy they have. Both
      were tried.
      ```
      self.addEventListener('install', () => self.skipWaiting())
      self.addEventListener('activate', (event) => event.waitUntil(
        caches.delete('offline-1').then(() => self.registration.unregister())))
      ```
    - `main.tsx` and the guide pages decline the install bar Chrome on
      Android shows along the bottom of the screen. Installing is in the
      browser's menu.
    - On an iPhone the home screen copy shares nothing with Safari: iOS
      keeps the two apart. It starts with no saved quests, no journal and,
      for a creator, no key for their page.

29. **The map on a quest is Google's (Dec 2026).** It was OpenStreetMap
    drawn by Leaflet. Google's terms (Maps Service Terms 15.2) do not allow
    its place data next to anyone else's map, and every stop has some.
    - `lib/googleMaps.ts` fetches Google's script and draws the pins and the
      line; `components/QuestMap.tsx` is the map. The Terms and Privacy
      pages carry the notices Google asks for.
    - The key is "MoodyEat website map" in Google Cloud. It can only draw
      maps, and only on moodyeat.in, www.moodyeat.in, the Vercel previews
      (`*-arpi1404s-projects.vercel.app`) and localhost ports 5173 and 5500.
      A site at any new address needs adding to it first. The backend's key
      is a different one.
    - Vercel holds it as `VITE_GOOGLE_MAPS_KEY`, for Production and Preview,
      and builds it into the site. Anyone can read it there, which is
      expected: its limits are what protect it. This repository is public,
      so keep it out of here.
    - No key, a blocked script, a refused key or a used-up daily limit: the
      map is left out and the rest of the page works. Past the limit Google
      does not tell the page: it draws the map under a "This page can't load
      Google Maps correctly" pop-up, so `onMapsRefused` looks for that pop-up
      (seen with the limit set to 1 on 20 Dec 2026). To see it again without
      touching the limit, change the verdict in Google's answer: field 9 of
      `GetViewportInfo` is 1 for fine, 2 for the pop-up, 3 for refused.
    - If one of Google's own files does not arrive, the box stays empty until
      the page is reloaded. Each quest opened also leaves about 1 MB of
      Google's map in memory until then.
    - Each quest page opened is one map view. Moving the map and changing
      stops are free. Google's India price list has 70,000 free a month,
      the worldwide one 10,000. A daily limit of 300 stays inside both
      (`cap-map-views-per-day` in Google Cloud, set 20 Dec 2026). Raise it
      there if quests open without a map on busy days; it starts again at
      midnight Pacific time. Google's 3D maps, which the key would also
      draw, are limited to 0.
    - Google is told the site's address but not the page's
      (`auth_referrer_policy`), because a quest's link is private.
30. **Back closes what is open (Dec 2026).** On a phone, going back with the
    planner open left MoodyEat, and after the ✦ button on the home page it
    did nothing. The planner, Share, Swap, Change plan and the rest are only
    React state, so the browser never knew that anything had opened.
    - `lib/panelHistory.ts` gives every open panel one step of its own in
      the browser's history, at the page's own address. **A new panel needs
      one line, `useBackCloses(open, close)`**; without it, Back leaves the
      page behind that panel.
    - The router is not told about these steps. To it a new step is a new
      page: the quest would load again and draw another paid map.
    - The steps are added when someone taps. Chrome and Safari pass over
      steps that a page adds by itself.
    - A planner that opens together with the page (a link to `/?plan=date`,
      or ✦ on another page) has no step: Back goes where the visitor was.
      In a new tab there is nowhere to go back to, so there it has one.
      Chrome lets Back use that one only after a tap on the page.
    - A page opened from inside a panel takes the place of the panel's step
      (`replace: onPanelStep()`), or Back would need one press more.
    - A quest that is ready after the visitor went back, or closed the
      planner, does not open. Its Google calls are already spent.
    - Panels add nothing to the visitor counts: their steps have no address
      of their own.
    - Left as it is: on a laptop the top bar sits above the planner, and
      using it while the planner is open leaves one Back press too many.
      Within a few milliseconds of a quest opening, Back can leave the
      address of the page before in the address bar.

31. **Security fixes (Dec 2026).** Taken from `feature/3quests`, which holds
    them too, along with work that is not for main yet.
    - *Photo endpoint.* `place_id` must look like one (it goes into an
      address asked of Google with our key), widths snap to 400/800/1600 (each
      size is billed), the cache is capped at 48 MB, and "no photo" is
      remembered for an hour. Needs a backend deploy to take effect.
    - *Headers.* `vercel.json` sets them for every page; the `/inbox`
      `no-referrer` comes after the general one and must win. Check on the
      live site after publishing: `curl -sI https://www.moodyeat.in/inbox`.
    - *Packages.* `npm audit` is at 0, with no major upgrade.
32. **Plans abroad: local currency, miles, walkable stops (Dec 2026).**
    - *Currency.* `place.price_range_local` holds Google's own range in the
      place's money. The `*_inr` fields stay rupees only and are empty abroad,
      since saved and shared quests and older copies of the site read them as
      rupees. Show prices only through `lib/budget.ts`: it hides the made-up
      rupee figures older foreign quests carry, writes "$$" when Google gives
      a level but no amount, and gives no total unless it can be added up.
    - *Country.* `places.postalAddress.regionCode` was added to both searches
      (Pro tier, so no dearer). `lib/country.ts` falls back to the end of the
      address, then the phone code, for quests without it. US and UK distances
      are in miles.
    - *Walkable.* After the first stop, a good place within 800 m goes first,
      then one within 1.6 km, then the rest by score (`_split_near`). It must
      be nearly as good and fit the budget nearly as well. When a full search
      holds nothing walkable, the streets around the previous stop are
      searched: at most one more paid search per later stop. Applies in India
      too. Rivers are not detected; distances are straight lines, so this
      only makes crossing one unlikely. The first stop is chosen as before.
    - Checked against made-up places in New York, London and Hyderabad, not
      against live Google. Deploy the backend first; the site works with the
      old one, but shows "$$" and never "$20–30".
33. **Reddit feedback: plans that hold up (Dec 2026).** From a Delhi user's
    review of a Hauz Khas plan.
    - *Films.* A cinema stop lasts `FILM_MINUTES` (150) in the generator too,
      not the hour an activity gets, so the opening-hours check now sees when
      the film really ends and drops a bar that would be shut by then. The why
      line says to check showtimes; swaps and added cinemas say the same. A
      solo night is now dinner, dessert, then the late show, since few dessert
      places are open when a film ends. (`_dwell_for`, `_FILM_NOTE`.)
    - *Chosen start time.* A short plan built around a meal moved a 17:30
      start to the 19:00 dinner hour without a word. Now, when the person
      chose the time, one non-meal stop from the long plan goes first (a walk,
      then dinner at 19:00). If none can be found, or the plan is one stop, it
      still starts at the meal hour but `start_note` says why ("Dinner places
      get going around 7 pm, so this plan starts then, not at 5:30 pm."). Any
      other chosen start that moves 10+ minutes also gets a note.
    - *Places of worship.* `is_place_of_worship` (Google's tags, or a name like
      temple, mandir, masjid, church, gurudwara, dargah) keeps them out of
      every generated plan, for every occasion and hour, and out of swap and
      add suggestions. It used to apply only to date and friends plans after
      17:00. People can still add one by name. Birla Mandir and the Bull
      Temple were taken out of their hand-made quests; the Bangalore one is
      now "Basavanagudi: Bugle Rock to Butter Dosa", and its old guide address
      redirects.
    - *Chains.* `is_big_chain` (coffee, fast-food and dessert chains: Tim
      Hortons, CCD, Starbucks, McDonald's...) takes 0.06 off the score, about
      what 700 m more travel costs: an independent place a little farther on
      wins, but a chain still beats one with few reviews. Sit-down chains and
      Social are not on the list.
    - *Saved.* Shuffle and Change plan make a new quest id, so the saved copy
      used to stay the old plan. Now the new plan takes the saved one's place
      (same position and saved date, `lib/savedList.ts`), the toast says
      "Saved has this one now", and Undo / "Back to the last one" puts the
      old one back. Links already shared still show the plan as it was when
      shared: they are fixed by design. Event: `saved_quest_redrawn` (source).
    - *First city.* A visitor more than 40 km from every city now opens on
      the closest one within 1,500 km (Jaipur sees Gurgaon, Chennai
      Bangalore), else Hyderabad. Delhi was already counted as Gurgaon. There
      is still no Delhi set: it needs real places checked with
      `verify_curated`, which needs the Places key.
    - Server changes, so deploy the backend; the old site works with it.

37. **Reporting a shared quest or a creator page (Dec 2026).** "Report this
    quest" and "Report this page" open a panel on the site instead of the
    Instagram account: pick one of six reasons, add up to 500 characters if
    you like, and send. Reports land in the inbox (item 24), where the team
    can take the quest or page down. Google Play asks this of an app that
    shows what its users wrote: rules they agree to, a way to report inside
    the app, and action on reports.
    - **What is kept** (`backend/report_store.py`): a random report id made
      by the page, quest or page, the quest's short code or the page's
      handle, the reason, the words, and when. Nothing about the sender: no
      IP address, no user agent. The words are never logged, and the error
      for a bad request never quotes them. Firestore collection
      `content_reports` on Cloud Run, table `content_reports` in the local
      SQLite file.
    - **`POST /api/report`** answers 204. 413 over 8,000 bytes, 422 for
      anything invalid, 503 if the store fails (the log line is
      `content_report_failed err_type=<class>`, nothing else). Sending the
      same report id again replaces that report, so a retry after a failure
      never makes two. Reports have their own rate limit, 10 a minute and
      30 an hour per caller (`rate_limit.py`), below feedback's 20 and 60.
    - **In the inbox** reports come first, newest first, 200 at most ("200+"
      when there are more). Each says whether its quest or page is still
      there, checked without counting a view. "Take it down"
      (`POST /api/feedback/inbox/reports/<id>/take-down`) deletes the quest
      (`quest_store.delete_quest`) or the creator page
      (`creator_store.delete_creator`) for good and marks the report "Taken
      down". "Delete report" (`DELETE /api/feedback/inbox/reports/<id>`)
      removes the report. Both ask first, and both need the inbox key.
    - **A page taken down takes its manage link with it**: the creator
      cannot get the page back. A quest taken down still appears in a
      creator page's list of ids, but the page leaves it out when it is read.
      Its link shows the usual "Quest unavailable", and a page's address
      "There is no creator page here."
    - **If reading reports fails, the whole inbox shows an error**, ratings
      included.
    - **The rules** are "What you can share" in the Terms
      (`/terms#sharing-rules`). The Share panel says "By sharing, you agree
      to our rules for shared quests.", and the page editor (`/manage`) says
      the same under Save. The privacy page's "Reports" part says a report
      stays in the inbox until the team deletes it, and that whoever sent
      one can ask for it to be removed, as with feedback.
    - Not built: blocking a person (there are no accounts), telling the
      person who shared it, and any alert when a report arrives. Look in the
      inbox.

Also merged during this period (by the owner, not this engagement):
**`51645a2`** — dark editorial share-card redesign PR + `/api/quest-og`
crawler preview function.

34. **Plans a local would make: a test on the live site (22 Dec 2026).**
    24 plans were built on the live API (Delhi, Mumbai, Bangalore, Chennai,
    Hyderabad, Kolkata, Pune, Jaipur, Indore, Goa, Varanasi, Noida, Brooklyn,
    Dubai) and read the way a new user would. What was wrong, and the change:
    - *Plans left the area asked for* (7 of 24). Colaba went 8 km to a
      bowling alley in Worli and back; Lower Parel went to Sion; Sector 62
      was all in Gaur City; Hauz Khas Village never entered the village.
      `_fill_stop` now sweeps the stop's kinds of place **inside the area
      first** (`_AREA_REACH_M`, 3 km, `_search_in_area`) and only then goes
      wider, so a later kind in the area beats an earlier kind far away. A
      stop after the first is never both outside the area and more than
      `_MAX_HOP_OUT_M` (5 km) from the stop before it: it is left out for a
      spare (`too_far`). The first stop counts "near" as a walk
      (`_FIRST_STOP_NEAR_M` 1.5 km → 800 m, falling off over
      `_FIRST_STOP_FALLOFF_M`). No extra search where the area has the place.
    - *Junk places.* A pet-fish shop as an aquarium (`aquarium` now needs
      4.0★ and 1,000 reviews), a residents' welfare park
      (`_PRIVATE_PARK_NAME_RE`), a wholesale bakery (`wholesaler` on the type
      denylist), a banquet hall for dinner (`_NOT_A_TABLE_RE` on MEAL and
      DINNER).
    - *Stop lengths.* `_dwell_for`: a museum, zoo or planetarium is 60 min,
      a gallery or monument 45 (was 30), a meal at an expensive or
      fine-dining place 90 (was 60).
    - *The sea.* Open ground with no listed hours counts as open
      (`_NO_GATE_PRIMARY_TYPES`); a beach keeps out of the midday heat like a
      park. Finding the beach took two tries, see below.
    - *Reasons.* More than 3 km is "a longer ride", not "a quick ride"
      (mirrored in `DISTANCE_NOTES`, `questBuild.ts`); a place with 5,000+
      reviews and under 4.3★ says it is one of the best-known around.
    - More chains known (Nothing Before Coffee was the dessert stop in three
      cities).
    Tests: `tests/test_plan_area.py` (35). **Tried and taken back:** a
    smaller park lingering only 30 min before a held meal. It broke two
    promises the plan makes on purpose (lunch not before 12:00, a date's
    dinner at 19:00). **Not changed, owner's call:** a start from 18:30 opens
    with dinner (`_PLAN_PART_FROM`); two hours in one park before lunch
    (`_LINGER_MAX_MIN_OUTING`); the intro's occasional slip ("a walk for
    Campal Gardens").

    **Deployed 22 Dec 2026 (revision `moodyeat-api-00031-h2b`) and 12 of the
    plans built again on the live site.** Held up: Colaba (dinner, a cinema
    1 km off, a bar a walk away), Lower Parel (all three stops within
    1.6 km), Dubai Marina (all on foot), Olive at 90 minutes, "a longer
    ride" in Kolkata, no residents' park in Madhapur. Did not:
    - *No beach in Juhu, Besant Nagar or Marine Drive.* The first try asked
      Nearby Search for `beach` in the same request as `park`. Google took
      the request and returned fifteen gardens and no beach: **Nearby Search
      (New) does not return beaches** (they carry `beach`, `natural_feature`,
      `establishment` and no `point_of_interest`). Text Search does, so
      `beach` is now a phrase search like courts (`_PHRASE_SEARCHES`), and
      the first type of STROLL, SIGHT, SOLO_SIGHT, FAMILY_FUN and
      FAMILY_MORE. What comes back for "beach" is also Olive Beach (a
      restaurant) and a mall on Beach Road, so `_is_a_beach` keeps a place
      with the `beach` type, or one named a beach with no business type
      ("Besant Nagar Beach", 45,000 reviews, is filed as an attraction
      only), at 4.2★ and 2,000 reviews, and marks it `primary_type="beach"`.
      Looked for in the area only (`AREA_ONLY_TYPES`), once to a plan
      (`_one_beach`), 45 minutes. **Cost:** where a beach is found it takes
      the place of the park search; elsewhere it is one more Text Search for
      a plan with a walk, sight or family stop, and none at all inside
      `_NO_SEA_NEAR` (Delhi NCR, Bangalore, Hyderabad, Pune and nine more
      inland cities).
    - *McDonald's as a friends' dinner in Noida, "one of the best-known
      places around here".* Burger and pizza counters are passed over for a
      meal while a place with tables exists (`_NOT_A_TABLE_RE`), and a chain
      is never called best-known (`_why`).
    Still there, and the owner's call: Hauz Khas Village rides 2.9 km to a
    bowling alley because a friends' night has an activity stop and the
    village has none (a walkable area would do better without it); a film
    after dinner ends past midnight with the bar still to come.

35. **A trial: a text model in the plan builder (22 Dec 2026).** Built on
    branch `feature/ai-local-knowledge`, with the second beach fix of item
    34. **Merged into `main` on 23 Dec 2026 (`25dfd08`) and live since
    then with the two plain rules ON and the text model's part OFF**
    (server revision `moodyeat-api-00050-zim`, `PLAN_NEAR_AND_EARLY=true`).
    The second beach fix and the burger-counter fix went live with it; they
    are not behind a setting and had been in every test build. **Three
    rounds. Round one (22 Dec): it
    fixed 6 faulty plans of 30 and broke 6 good ones, and a plan took 16 s,
    not 6. Round two (23 Dec), after the review was tightened: fixed 5,
    broke none, 8 s against 7. Round three (23 Dec): the review's two real
    catches written as plain rules with no model (`PLAN_NEAR_AND_EARLY`):
    every hop over 2 km and both midnight films gone, no plan worse, no
    slower. The rules are ready; known-for is not.** All three rounds are in
    `AI_TRIAL_RESULTS.md`. The owner's question was how far
    hand-written rules can go; the answer tried here is to let a model make
    the two judgement calls the rules cannot, and to let nothing it says
    reach a plan unchecked. It does not learn from visitors: at 21 plans a
    month there is nothing to learn from yet.
    - **Off unless set.** `PLAN_AI_KNOWN_FOR`, `PLAN_AI_REVIEW` (both false),
      `PLAN_AI_TIMEOUT_SECONDS` (4). It uses the text model that already
      writes the intro (`TEXT_MODEL_*`). With the settings off the builder
      makes no new call and gives the plans it gave before.
    - **What the area is known for** (`plan_ai.known_for`). The model is
      asked for up to 4 place names for the area, outing and hour. The first
      3 are looked up by name on Google (`search_by_name`). A name is used
      only when Google finds it within 3 km under a matching name
      (`_same_place`), at 4.0★ and 100 reviews or more, not a chain and not
      a place of worship (`_confirmed_spot`). This is how a lake or a
      promenade gets in: Nearby Search never returns them (item 34). A
      confirmed spot is tried first by any stop it is the kind for, and then
      has to pass every check a searched place does, plus three of its own
      (`_fill_stop`): the stop must be looking for its kind at that hour (no
      lake after dark, in the midday heat or in rain: `searched_under`); a
      sight is for a walk or sight stop, not for the game of bowling that
      would settle for one; and its price must fit the budget outright
      (`_NAMED_MIN_PRICE_FIT`).
    - **A read of the finished plan** (`plan_ai.review`). The model sees each
      stop with up to 5 other places that passed the same checks, and says
      keep, swap or drop for each. It can only choose from that list: a
      place it names itself is ignored. The plan is then **built again by
      the rules** (`_build` in `assemble_quest`) with the rejected places
      ruled out, so hours, distances and meal hours are still checked. The
      meal is never dropped, a swap never costs a stop, and if the advice
      does not leave a whole plan the first plan is kept. **Limits added
      for round two** (constants above `assemble_quest`): an alternative is
      offered only within `max(hop + 300, 800)` m of where the pick was and
      rated no more than 0.5 lower; a swap is undone if it adds over 400 m
      or turns a walk into a ride (`_spreads_out`), and the whole review if
      it adds over 600 m; a stop may be left out only for a film ending
      after 23:00 or a hop over 2 km (`_may_be_left_out`), never the meal
      or a stop before it; a far stop gets a nearer place, or, with none,
      the spare stop makes up the number (`no_nearer`) and later stops are
      chosen again; any other "drop" becomes "next best"; a beach and a
      confirmed sight are never swapped out; a known-for restaurant, cafe or
      bar is used only within 1.5 km of the stop before it; an outdoor
      sight within 150 m of a known-for garden is not the next stop; where
      the rules found a beach and the model named none, its sights are not
      used for the walk; the known-for prompt says what suits each outing
      (`_SUITS`). The known-for question now runs alongside the first build
      and the intro is written while the plan is reviewed.
    - **Two plain rules, no model** (`PLAN_NEAR_AND_EARLY`, false unless
      set; `backend/tests/test_near_and_early.py`, 25 tests). As each stop
      is filled (`_pick_viable_candidate`): no stop after the first is more
      than 2 km (`_DROP_RIDE_M`) from the stop before it, and a film that
      would end after 23:00 is not a stop (`_film_ends_after`). The first
      stop is not held near the centre: a beach may be the ride. A stop
      with nothing near is filled by the spare stop. The meal is never lost
      to the rule: with nothing near it takes its ride
      (`quest_meal_a_ride_away`). If holding the plan near would cost more
      than one stop, cut a plan of two to one, or lose the meal, the plan
      is built as before (`_near_rule_gives_way`, `_build_near`); the film
      rule stays on even then. A date's dinner search that finds only
      places a ride away is made again around the stop before it, and used
      with 3 places or more (`intent_search_all_a_ride_away near=`);
      otherwise the stop searches by type. With known-for on, a named place
      to eat, drink, shop or play is not used if the plan with it is over
      600 m more spread out than the rules' own (`rules_plan` in
      `assemble_quest`); a named lake or promenade stays.
    - **Fails open.** No model, a slow answer, an answer that is not JSON,
      or any error in this code: the plan is the one the rules made.
    - **What is sent to the model:** the area's name, the kind of outing,
      the day, hour and budget, and names, ratings and distances of places
      Google returned. Never a position, never the site's name, nothing
      about the visitor.
    - **`ai_notes` on the plan** (only when a setting is on; the site does
      not show it): what was named, what Google confirmed, what the review
      changed, and the model's one line about each place it kept. That line
      is its own words and nothing can check it, so it is **not** shown to
      visitors.
    - **Cost per plan, both on:** up to 2 model calls and up to 3 Text
      Searches. The list of names is kept for a day per area, outing and
      part of day; the lookups are not kept. Logs carry the time taken:
      `plan_ai_known_for ms=`, `plan_ai_review ms=`, `quest_known_for`,
      `quest_review_applied`, `quest_review_not_applied`.
    - **Checked:** `tests/test_plan_ai.py` (68, with a pretend model and a
      pretend Google); the whole backend suite (only the 103 `[firestore]`
      failures); 8 plans through the real app on the demo API, trial off and
      on. Each rule's test was seen to fail with the rule switched off.
      The model is not configured on this Mac, so what the real model says
      can only be seen on the server (the two rounds below).
    - **How to judge it.** A fixed list of about 30 requests (the 24 of item
      34, plus Madhapur, Bandra, Juhu, Besant Nagar, Marine Drive). Build
      each twice on real Google data, trial off and on, and count faults
      against the checklist of item 34 (15 of 24 had one). Also count: time
      added, how often the model's answer was unusable, how many names
      Google confirmed, and how many review changes made the plan worse.
      Then the owners read the two plans side by side for areas they know.
    - **What runs on the server (as of 23 Dec 2026).** Visitors are on
      `moodyeat-api-00050-zim`, built from `main` at `25dfd08`: rules on,
      model off. It was deployed with `--no-traffic --tag next`, six real
      plans were built on it, and then
      `gcloud run services update-traffic moodyeat-api --region asia-south1
      --to-latest` moved every visitor to it. **Traffic follows the latest
      deploy again**, so an ordinary `gcloud run deploy` goes live by
      itself. To go back: `gcloud run services update-traffic moodyeat-api
      --region asia-south1 --to-revisions moodyeat-api-00031-h2b=100`
      (the version before the rules), or redeploy with
      `--update-env-vars PLAN_NEAR_AND_EARLY=false`. The service's settings
      now carry `PLAN_NEAR_AND_EARLY=true`, `PLAN_AI_KNOWN_FOR=false`,
      `PLAN_AI_REVIEW=false`, `PLAN_AI_TIMEOUT_SECONDS=8`, and the next
      deploy inherits them. **A deploy with `--no-traffic` pins traffic to
      the current version by name** (this is what happened on 22 Dec):
      after one, an ordinary deploy does not go live until `--to-latest` is
      run again.
      Still there from the trial (commit `3472dc5`), each with no visitor
      traffic and its own settings:
      `trial` (`moodyeat-api-00047-joj`: rules on, known-for on, review
      off, timeout 8 s) at
      `https://trial---moodyeat-api-tm4cqfantq-el.a.run.app`, `rules`
      (`moodyeat-api-00048-rep`: rules on, no model) at
      `https://rules---moodyeat-api-tm4cqfantq-el.a.run.app`, and `base`
      (`moodyeat-api-00049-qay`, everything off) at
      `https://base---moodyeat-api-tm4cqfantq-el.a.run.app`. A page at
      moodyeat.in may call any of them. When redeploying them, deploy the
      copy whose settings should stay on the service last. Made with
      `gcloud run deploy moodyeat-api --source backend --region asia-south1
      --no-traffic --tag trial --update-env-vars PLAN_AI_KNOWN_FOR=true,...`.
      (Between 22 and 23 Dec visitor traffic was pinned to
      `moodyeat-api-00031-h2b` by name; the go-live above ended that.)
    - **Round one (22 Dec), on 30 requests built twice** (same code, AI off
      and on; 8 rebuilt with the AI off came out identical, but that was
      the 10-minute search cache: a day later the rules' own plans differed
      in places, so not every difference was the model's):
      - Plans with a clear fault: 10 with it off, 10 with it on. Fixed 6
        (three rides in Hauz Khas Village, a film ending past midnight in
        Colaba and Dubai, a painting shop as a gallery, a counter as
        dinner, a 3.4 km ride for chain coffee on Marine Drive). Broke 6.
        My read of the 30: 7 better, 6 worse, 7 mixed, 10 the same.
      - **Known-for mostly helped.** 72 names, 44 confirmed by Google.
        Durgam Cheruvu, Deer Park, Lodhi Garden, Marine Drive, Toit,
        Mocambo, Peter Cat, German Bakery. Names it could not get past the
        check: ghats (worship rule), "Hauz Khas Complex" (Google calls it
        the fort), "Juhu Beach" (the name lookup did not return it; the
        beach search did).
      - **The review did the damage.** 28 swaps, 9 drops. Seven plans got a
        swap to a place further away (Besant Nagar: 600 m and 150 m became
        2.7 km and 2.4 km; Williamsburg: 3.8 km and 2.7 km), and it took
        Miramar Beach out of a Panjim sunset. Four plans lost a stop that
        should have stayed (a dessert, a children's play zone). It keeps
        things it says are wrong (a roundabout it calls a roundabout).
      - **Bugs of this code it showed.** A dropped first stop moves the
        meal to the plan's start, before its hour (dinner at 18:00 in
        Indiranagar). A swap or "next best" has no limit on how much
        further it may be. A second stop can be inside the first (Bara
        Gumbad after Lodhi Garden).
      - **Speed.** A plan took 6.3 s (middle value) with it off and 16.3 s
        with it on; 18 of 30 took over 15 s. Each question took 0.5 to
        10 s; 6 of 30 known-for and 5 of 31 reviews got no answer in 10 s.
        With the default 4 s limit about half the answers would be lost.
        **Not only the trial:** on the copy with it off, the intro was not
        written in its 8 s on 11 of 38 plans. The text model is slow today
        for the site as it is.
      - **The beach fix of item 34 holds on real data** (AI off): the beach
        is the walk in Besant Nagar, Juhu (twice), Marine Drive (Girgaon
        Chowpatty) and Panjim (Miramar). McDonald's is gone from the Noida
        dinner; Haldiram's in the mall took its place.
    - **Round two (23 Dec), the same 30 with the limits above.** AI off
      against AI on, one build each:
      - Plans with a clear fault: 10 off, 5 on. **Fixed 5, broke none.** My
        read: 10 better, 0 worse, 6 mixed, 14 the same. Hops over 2 km: 5
        off, 1 on. Distance over all 30 plans: 45.7 km off, 38.0 km on.
      - **Known-for did most of the good.** 90 names, 53 confirmed. Deer
        Park, Lodhi Garden and Bahrisons, Marine Drive, Carter Road,
        Mocambo and Peter Cat, Toit, Olive.
      - **The review asked for 16 changes; the limits undid 5.** Its real
        wins were two films ending after 23:00 and two stops over 2 km
        away. **Both are tests a plain rule can make** with no model, every
        time. Its judgement swaps added little (one chain coffee for
        another), and it still states things that are false (a 1.6 km hop
        as "more than 2 km", a bar as "a chain"); two needless changes got
        through (T. Nagar's park, Connaught Place's coffee).
      - **Still wrong with it on.** Three plans a stop short (a film left
        out with nothing in its place in Colaba and Dubai; 3 of 4 in Hauz
        Khas). A known-for dinner or bakery adds a ride to a walkable
        evening (Bandra, Jubilee Hills, Koregaon Park): the 1.5 km limit
        covers the hop before it, not the hop after a first stop. Not
        fixed: a 2.5 h film before dinner (Noida), 2 h at a roundabout
        (Jaipur), the KR Puram ride in Indiranagar (the rules' search
        centre, not the model).
      - **Speed.** 7.1 s off, 8.0 s on (middle values); slowest 12 s and
        15 s. All 60 questions answered inside 8 s, middle value 1.5 s.
        **Partly the day:** the model was quicker than on 22 Dec, and on
        the pass before this one 4 of 60 went unanswered. On a slow day
        the review can add up to its 8 s; known-for adds little because it
        runs beside the first build.
      - **Cost per plan, both on:** 2 model calls and up to 3 name lookups
        on Google (not cached: Google's terms).
    - **Round three (23 Dec), the same 30 on three copies at once**: as
      now, rules, rules + known-for (review off everywhere). Built twice.
      - **Rules against as now:** hops over 2 km 5 → 0 (both builds),
        films past 23:00 2 → 0, distance over all 30 plans 47.1 → 32.2 km
        (48.2 → 33.3 on the second build), 4.5 s → 4.8 s (3.3 → 3.6).
        8 plans changed: 7 better, 1 arguable (Indiranagar: no 3.6 km ride
        now, but all four stops sit by a mall 3.5 km from Indiranagar),
        none worse. Cost: the Hauz Khas night out is 3 stops of 4, and
        Marine Drive's dinner is the plain restaurant next door (the
        search for a date's dinner found 1 place within 2 km, too few).
      - **Known-for on top of the rules (first build only):** 84 names, 48
        confirmed; 15 more plans changed: 8 better, 3 mixed, 3 worse, 1
        the same. The 3 worse are one fault: a named restaurant in a plan
        that had been all on foot (Bandra splurge, Jubilee Hills, Park
        Street). The 600 m limit above was written for it (`3472dc5`) and
        passes its tests, but **has not been seen on real data**. Two
        plans took over 10 s.
      - **The text model ran out of allowance during the second build.**
        HTTP 429 "quota exceeded" on 29 of 30 known-for questions and on
        the intros of all three copies. The live site uses the same model
        (`TEXT_MODEL_*`) for its intro: a plan built on the live site at
        01:50 IST on 23 Dec got the plain built-in intro
        (`narrative_fallback status=429` on `moodyeat-api-00031-h2b`).
        Plans are not affected. The trial's calls are the likely cause.
        **Known-for makes every plan ask the model twice**, so it should
        not go to visitors on a free allowance.
    - **Where this leaves it.** The owner said yes to the rules on 23 Dec
      and they are live (above): 60 plans on real data before the switch,
      none worse, no error, no model, no slower; 9 more built on the new
      version around the switch, all as expected. **Known-for is on `main`
      but switched off, and should stay off until three things are done:**
      (1) the live intro is being written again (the model's allowance);
      (2) one more build of the 30 on the `trial` copy shows the 600 m
      limit undoing the three worse plans; (3) the text model is on a plan
      that does not run out, since known-for asks it twice per plan. Then
      it is one setting (`PLAN_AI_KNOWN_FOR=true`), no new code. The
      model's plan check (`PLAN_AI_REVIEW`) has no reason to come back:
      the rules do its useful part.

35. **A Christmas look (Dec 2026).** The first screen of the home page turns
    gingerbread brown: snow, a moon, a forest, a reindeer behind the plan
    card, a tree on a wide screen. The logo and the phone's ✦ button wear a
    cap on every page. Layout, words and buttons are as before.
    - **The switch is `SEASON` in `frontend/src/lib/season.ts`.** It has a
      first and a last day (1 Dec 2026 to 1 Jan 2027, by the visitor's own
      clock), so it ends by itself. `null` turns it off. For one build, set
      `VITE_SEASON=off` or `christmas`; in one tab, open
      `/?season=off`, `christmas` or `default`.
    - `tone` picks the colours. `cocoa` is the owner's choice; `pine` and
      `berry` also work, and `/?tone=pine` shows one in a tab.
    - Everything it draws is in `season.css`, `components/SeasonDecor.tsx`
      and `assets/season/`. Off, the page has no trace of it and none of the
      pictures are downloaded. On, they add about 4 kB.
    - The hero's text is light only while `data-season-scene="on"` is on
      `<html>`, which `SeasonDecor` sets once the backdrop is there. Keep the
      two together, or the text is white on cream.
    - Decorations are `::before` and `::after` of what was already there and
      never take a tap. **If you add a pseudo-element to the plan card, the
      main button, an occasion card, the logo or ✦, look in `season.css`.**
    - Nothing moves for visitors who ask for less motion, and nothing moves
      while the page is scrolled past the hero or a panel is open.

36. **Phones first (Dec 2026).** Most visitors use a phone. A check of every
    page at 360×640, 390×664 and 430×750, in Chrome and in Safari's engine,
    found buttons below the screen's edge, hidden messages, panels with no
    way out, and story pictures without photos on iPhones.
    - **Panels keep their button on screen.** A panel with `sheet--foot` puts
      its button, and any message above it, in a foot that stays put while
      the rest scrolls, on laptops too. Every panel has a bar to pull down
      and a ✕ (`components/SheetControls.tsx`); the tour closes with "Got it".
    - **Hover rules only apply with a mouse.** Every `:hover` rule sits inside
      `@media (hover: hover)`, because on a phone a tapped button otherwise
      stays highlighted. Put new ones there too.
    - **Small red text uses `--accent-ink`**, a darker red that is easier to
      read on cream. A look with a dark background has to set it as well as
      `--accent`, as `season.css` does.
    - **Boxes use 16px text**, or an iPhone zooms in when one is tapped.
    - **On a touch screen nothing puts the cursor in a box by itself**
      (`lib/touch.ts`): that opens the keyboard over half the planner.
    - **The story picture is drawn by `lib/cardPicture.ts`**, not by
      html-to-image's `toPng` or `toBlob`. Safari draws the card before the
      photos inside it are ready, so its first drawing has empty boxes. The
      card is drawn again every 0.1 s until no photo box is one flat colour,
      20 times at most. Check any change to the card in Safari's engine:
      Chrome never shows the problem.
    - The card's title gets smaller until all of it fits (40px at least).
      Its day line comes from `pictureDayLine` in `lib/startTime.ts`.
    - Durations read "4h 5m" everywhere (`durationText` in `lib/catalogue.ts`),
      chat previews included (`api/quest-og.js`).
    - Stopping a quest in progress can be undone for 8 seconds.
    - A hint waits until the whole button it points at is on screen.
    - **A built quest's address (`/quest/<id>`) opens only in the browser
      that built it**: the quest is kept in that browser's storage, and a
      phone browser's own Share button sends exactly that address. A friend
      now reads "This link only opens in the browser the quest was made in…"
      instead of an error. Not fixed yet, and the owner's call: put the plan
      in the address after `#q=`, or store each quest when it is built
      (which changes the privacy page's promise).
    - Left as it is: the home page's slide dots are 24px wide, a few buttons
      are 40px high, small text on the guides pages has 3.8–4.2:1 contrast,
      and with text 30% larger two stop names on the home page and the
      title in a quest's top bar are shortened.
40. **The wait while a plan is built (Dec 2026).** "Build my quest" folds the
    planner down around a steaming dumpling and three lines, instead of
    leaving the form on screen with a faded button. The wait is
    `components/PlanWait.tsx`, the drawing `components/Dumpling.tsx` (plain
    SVG, something of its own for each occasion), the words `lib/planWait.ts`.
    - **The lines move by the clock**, at 1.6 and 3.2 seconds, with a note at
      8. The server does each of those things but does not report how far it
      has got, so none is ever ticked off. If the steps in `assemble_quest`
      change, change the words.
    - **It takes no time of its own.** The plan opens the moment it is ready,
      and one just built no longer shows "Loading quest…" first
      (`QuestPage.tsx`).
    - **The form stays in the page, hidden.** A plan that fails brings it back
      filled in, at the same scroll place, with the reason above the button.
      One that fails at once (no signal) is held for 0.9 seconds, or the
      panel would only blink.
    - **A tap beside the panel does nothing during the wait.** More of the
      page shows then, and a stray tap would throw the plan away. The ✕,
      Back, Escape and pulling down still close it, and a plan that is ready
      after that does not open.
    - With `prefers-reduced-motion` only the small spinner on the current
      line moves.
    - Change plan keeps the wait it had. The card's buttons have their own
      (item 45).
    - A Vercel preview cannot show it: previews have no backend, so they
      cannot build a plan.

### Analytics events added
`quest_generated` (occasion, budget, day_part, stops_requested, stop_count),
`quest_reshuffled`, `quest_feedback` (quest_id, rating, occasion, budget;
the first time a rating is confirmed for a quest, replacing the old 👍/👎 `vote`),
`quest_feedback_message` (quest_id, rating; a message was confirmed, never its
text), `quest_visit_feedback` (quest_id, rating, with_note; item 25), `custom_quest_created`,
`build_own_tapped`, `stops_reordered`, `quest_shared` (share_method now
includes `whatsapp`, and `phone_menu` for "More apps" on touch screens; since
item 36 Copy link counts only when the link really was copied), `shared_quest_opened` (short_id — recipient opened a
/q/ link; server-side `views` in the quest store counts the same thing
without needing the analytics provider), `custom_quest_created` also carries
`has_creator_name`. `quest_stop_undone` (quest_id; item 36). Since item 36
`hint_shown` counts a hint only once its whole button is on screen, so it
reads lower than before. `quest_report_tapped` (short_id) and
`creator_report_tapped` now count opening the report panel (before item 37
they counted taps on the Instagram link), and `report_sent` (kind, reason;
item 37) counts reports the server kept, never their words or what they
point at. A present (item 38): `gift_band_tapped`, `gift_demo_unwrapped` and
`gift_demo_for` (occasion) lead to one; `gift_wrap_opened` (source: plan, share
or bar), `gift_tried` and `gift_sent` (method, paper, surprise, has_note,
has_name) are the sender; `gift_unwrapped` (surprise), `gift_reply_tapped`,
`gift_plan_opened` and `gift_make_own_tapped` are whoever got it. A sent one
is also a `quest_shared` with share_method `gift_whatsapp` or `gift_copy`.
`nye_for` (occasion; place: page or band; item 39) is a tap on New Year's Eve.
The card on a plan (item 45): `plan_card_tapped` (choice: cheaper, later,
shuffle or more), and `quest_plan_kept` (choice) when what came back was the
same or no cheaper and the plan stayed. `hints_replayed` is no longer sent, and
`hint_shown` now has only `share` and `checkoff`.
A group vote (item 44): `vote_ask_tapped` (ready_made), `vote_plan_built`
(fresh) and `vote_sent` (again, method, plans) are the sender; `vote_opened`
(closed, votes, maker, voted), `vote_cast` (plan, moved), `vote_named`,
`vote_plan_opened` (from) and `vote_build_own_tapped` are the group;
`vote_ended` (votes, ahead) and `vote_result_sent` are the sender again.
Pre-existing funnel
events unchanged.
37. **Search for anything in Swap and Add (Dec 2026).** A box above the kinds
    takes a place name or a craving ("ramen"). Frontend only: it calls the
    existing `POST /api/places/search`, centred on the stop the sheet is about.
    - The answer is plain places, so `searchedOption` in `lib/questBuild.ts`
      works out times, price and what changes, mirroring the swap and add
      routes in `backend/routes.py`. Change one, change both.
    - Cost: one Text Search per press of Search, never per keystroke, plus
      photos for up to eight results. The same words again in one sheet are
      free. The 20 a minute limit of that endpoint applies.
    - No rating bar: the person asked for it. The endpoint's own rules stay
      (within 50 km, no closed places, gyms, clinics, salons or shops of
      services). A stop already in the plan is shown, but cannot be picked.
    - The swap log gets our suggestions as "shown", so a searched place has no
      `chosen_rank` unless we had offered it. The words typed are never sent to
      it or to Umami (`stop_search`: mode and result count only;
      `stop_swapped` and `stop_added` have kind `search`).
    - On phones the sheet now keeps one height and the kinds one scrolling line.
38. **A plan as a present (Dec 2026).** Any plan can be wrapped, with a paper,
    names and a note, and sent. Whoever gets it unwraps it on their phone.
    `/gift` has one to try, `/g/<code>` is the real thing, and the home page
    has a strip that leads to `/gift`. Frontend only: `lib/gift.ts`,
    `components/gift/`, `pages/GiftPage.tsx`, `gift.css`.
    - **The names and the note are only in the link, after the "#"**
      (`giftHash`). A browser never sends that part to a server, and the
      privacy page promises it. Do not move them, log them or put them in an
      event. The plan is stored like any shared quest; when the store cannot
      be reached the link is `/g/x` and carries the plan too.
    - "Keep the places a surprise" hides them, it does not lock them: the
      same code opens the plan at `/q/<code>`. The mark for it (`s=1`) comes
      first in the link, so a link cut short by a chat still hides them.
    - The chat preview gives nothing away and has no `og:url`
      (`PAGE_PREVIEWS` in `api/quest-og.js`): that address would be the
      present without its names.
    - What was typed stays in the tab (`lib/giftStore.ts`), so Back, or
      WhatsApp taking the page's place, does not lose it.
    - **Open WhatsApp with `whatsAppFromTap` (`lib/whatsapp.ts`), never with
      `window.open`.** Instagram and other apps show links in a small browser
      of their own that may have no second window. Asking for one left a blank
      page, for the ordinary Share as well. Checked in Safari's engine set up
      that way, not inside Instagram itself.
    - The Christmas words end after 25 December by themselves.
39. **New Year's Eve (Dec 2026).** `/nye` asks who the night is for and opens
    the planner filled in for 31 December. From 26 December the home page has
    a band that does the same, in the place of the present's strip. Both end
    once nothing is left to start that evening and come back next December
    (`lib/newYearsEve.ts`).
    - **A date or a friends plan from 18:30 on the 31st ends at a bar that is
      open at midnight, and stays there until 00:15** (`_is_countdown`,
      `_held_for_midnight`, `NEW_YEARS_EVE_PLANS`). The bar is filled last,
      and what comes before it is over by 23:45, so a late start can have
      fewer stops than were asked for. Family and solo plans are as usual.
    - **On the page a long last bar goes by the clock** (`timedIn` in
      `lib/questBuild.ts`): in a plan we generated, a bar over 45 minutes, or
      one they are at when the year turns. It ends when it did, whatever is
      added before it; when something before it is removed, only the countdown
      gets longer. Moved off the end it takes 45 minutes until it is last
      again. It is always worked out from the times it was planned with
      (`time_block_planned`, kept by the page only), so an edit and its
      opposite change nothing. Every other stop keeps its length, as before.
      Until this, a bar moved to the front kept its three hours and dinner
      began at eleven.
    - Only a place's usual weekly hours are known. So every plan for 24, 25,
      31 December and 1 January says to call first, and one that ends before
      midnight says that too (`lib/specialDays.ts`). Never promise more.
    - Cost: the same searches, as long as a bar in the area is open at
      midnight. If none is, a friends plan makes one more, for clubs. If there
      is no bar at all, a two-stop date looks further out for one: 7 searches
      in a test, and 4 on another night.
    - A date usually starts at 17:30, which would be over by nine. On the 31st
      its usual start is 20:00 (`usualStart` in `lib/planOptions.ts`); a time
      somebody picked stays.
    - **The planner goes 13 days ahead, not 6**, on every day of the year
      (`PLAN_AHEAD_DAYS` in `backend/models.py` and `lib/startTime.ts`: change
      both). Rain more than a week ahead is not used.
    - The named days are in two places as well: `_NAMED_DAYS` in
      `quest_generator.py` and `specialDay` in `lib/startTime.ts`.
    - Any link can open the planner filled in:
      `/?plan=friends&day=2026-12-31&time=20:00&stops=2` (`lib/planLink.ts`).
      What it filled in is forgotten when the planner is closed.
42. **Fuller evenings (Dec 2026).** On 23 December the live site gave a
    friends night that was over at 22:18, a park that was there only to pass
    the time until dinner, after dark, and a splurge at ₹400 to ₹1,600 a
    head. The changes are for a start from 17:00 on, or the evening and night
    parts of the day. An earlier start gives the plan it gave before, stop for
    stop. Tests: `backend/tests/test_full_evenings.py`.
    - **Friends stay at their last bar for up to two hours, until 23:30 at
      the latest**, and never past its closing time (`_held_late`). Of the
      bars a search found, one that is open that late goes before one that is
      not, so this costs no search. As on New Year's Eve the bar is filled
      last, and a stop that makes up the number goes in before it, unless that
      would make it too late for the bar. It is not held when its hours are
      unknown, when it is a plain restaurant standing in for a bar, or when a
      length in hours was asked for. A bar swapped in for it is stayed at as
      long, or until that one shuts (`_stay_at_bar`, used in `routes.py`).
    - **"Add a stop" at the end of a plan with a bar in it leaves out what is
      shut by then** (`_still_open`, used in `routes.py`): at 23:30 that was
      half of what it offered. A place has to be open for another 30 minutes,
      and one that shuts before the stay is over comes last. It can leave
      nothing, and the page then says that none was found nearby. A place
      looked up by name is found all the same.
    - **No park once it is dark**, for a date and for a family
      (`DARK_EVENINGS`, `_openings_after_dark`). It is dark from 20 minutes
      after sunset. When that would catch more than the last fifth of the
      usual walk or park, a date begins with a coffee at 18:00, and a family
      with games under a roof or, with none in the area, with dinner at 19:00.
      In Delhi that is from late September to early March. The plan says why
      it starts later than asked (`start_note`). A beach still comes first
      while there is half an hour of light left and no rain. Sunset is worked
      out from the day and the place (`_sunset_min`), not looked up. When the
      forecast fails the place's clock is unknown, and the evening is as it was
      before. So it is where too little is open to make an evening without the
      park.
    - **A splurge dinner is looked for by phrase, whoever it is for**
      (`_SPLURGE_DINNER_QUERIES`; a date's always was), in place of the search
      by type: the dear places of an area are not its busiest. A table is a
      splurge when the middle of its price range is ₹1,300 a head or more
      (`_is_splurge_table`; "expensive" where only a level is known, "fine
      dining" where there is no price). A well rated one within 2 km goes
      first, then one within 3, and one from a recent plan after those. A
      shuffle draws from all of them. With none, the plan says so in front of
      its intro, and its title, budget and reasons are not those of a splurge
      (`_true_cost`).
    - **No search is wider than a stop may go** (`reach_m`). A later stop has
      to be within 2 km of the one before, or 5 when the plan would be short,
      so looking 10 km out for it was paid for and thrown away. This holds at
      any hour, and changes only what a shuffle has to draw from.
    - Cost: on saved places an evening takes 9% fewer searches than before.
      About one plan in 25 takes one more, or a few.
    - **When a plan is edited, the page takes that long bar by the clock**
      (`timedIn` in `lib/questBuild.ts`, item 39): it ends when it was planned
      to, takes 45 minutes once something is moved behind it, and gets the
      long stay back when it is last again. Kept at its length, a bar moved
      before dinner put dinner at about 22:00, when much is about to shut.
    - Still to do: "Swap" and "Add a stop" anywhere else do not look at
      opening hours, and never did. A solo evening begins in a dark park as
      before; where nobody serves drinks, the friends' stop for drinks is a
      second restaurant; and when the time chosen is already past, a plan
      before 17:00 can say that it starts at the next quarter hour and start
      later, at lunch.
    - `backend/.data/full-evenings-2026-12-24/` (outside git, on the owner's
      Mac) compares two versions of the plan builder on 49,248 requests in a
      minute, with no paid search.
43. **The first visit (Dec 2026).** Small things a stranger tripped over.
    - **The plan at the top of the home page can always still happen**
      (`heroQuests` in `lib/catalogue.ts`): first those whose start today has
      not gone by, then the others for tomorrow, and the card says which day.
    - **Its photo was chosen by eye** (`backend/curated/photos.py`).
      Google's first photo of a place can be an advert, and is for one of the
      25 plans. From 24 December the occasion's own picture stood there
      instead, so 25 plans shared four stock photos. Now it is only there when
      no photo comes. The server makes the choice, so every page that shows the
      place shows the same photo. Which stop's photo leads a plan is up to
      `leadStop` in `lib/catalogue.ts`, on the Saved page too.
    - A choice is kept as a short mark made from the photo's public id: its
      `name` is a new one in every answer from Google, and may not be kept.
      When none of a place's choices is on Google any more, Google's first
      photo is shown and the log says `place_photo_choice_gone`.
      `python -m scripts.place_photos` says
      which have gone; with a place id, it lists what there is to choose from.
      Both are free.
    - Every photo is paid for, so the card asks only for the one on show and
      the next, at the address the row uses. It moves on every 6 seconds, so a
      visitor who only watches has asked for all 8 or 9 of the city within a
      minute, and for none after that.
    - The card is one height whatever is in it: `--hero-photo` plus
      `--hero-words` in `App.css`. Under 750px high the photo gets what the
      rest of the first screen leaves, which keeps "More ready-made quests"
      clear of the round button. Adding a line up there means measuring again.
    - **Times are exact in the plan and in fives on show.** Never print
      `time_block_start` or `total_duration_minutes` as they are: use
      `shownTimes` (`lib/startTime.ts`) and `lengthText` (`lib/catalogue.ts`).
      A start goes up and an end goes down, so stops cannot overlap. Rounding
      the plan itself would not last: every swap re-times it, to the minute.
      `api/quest-og.js` and `scripts/generate-guides.mjs` cannot load
      TypeScript, so they round by themselves.
    - **`why_this_place` can be empty.** Show it with `stopLine`
      (`lib/questBuild.ts`), which also leaves out "Rated 4.4★ by locals" in
      plans saved or shared before this.
    - Only the pin in the location box asks for the visitor's location.
44. **A group decides (Dec 2026).** "Can't agree? Let them choose" on a plan
    puts it next to one or two others behind one link, `/v/<code>`. Everyone
    taps one, and the plan with the most votes wins. Server: `vote_store.py`
    and `vote_routes.py`. Page: `pages/VotePage.tsx`, `components/vote/`,
    `hooks/useVote.ts`, `lib/vote.ts`, `lib/voteApi.ts`, `lib/voteStore.ts`,
    `vote.css`.
    - **What can go next to a plan:** saved plans, then others this browser
      has, then "Build another one". A plan with nothing to build from, such
      as a ready-made one, gets the other ready-made plans of its city
      instead (`hooks/useCityQuests.ts`).
    - **Nobody signs in.** Each browser makes up a secret for each vote and
      sends it in a header. The server keeps a hash of it, as the key of that
      browser's one ballot. No phone number, address or IP is kept, and the
      privacy page says so. One person in two browsers is two votes, and
      private tabs can vote again, up to 40 ballots a vote.
    - **The code opens the names**, so it goes into no event, and
      `__moodyeatBeforeSend` in `index.html` takes it out of the addresses
      Umami gets. Counts and names go to a browser that has voted, to the one
      that made the vote, and to everyone once it is over.
    - It closes a day after it was sent, or two hours before the first plan
      starts if that is sooner. With less than two and a half hours to go it
      runs for half of what is left, and for a quarter of an hour at least
      (`closingTime`). Only the browser that made it can end it earlier, on
      any of the plans. A tie goes to the plan that reached its number first.
    - **The privacy page promises that a vote is deleted 30 days after it
      closes.** The code does it when the next vote is made. For it to happen
      without one, Firestore needs this rule, once:
      `gcloud firestore fields ttls update expires_at --collection-group=group_votes --enable-ttl`.
      By hand: `vote_store.delete_vote("<code>")`. The plans in a vote are
      ordinary shared quests, and stay.
    - Plans with the same title, as those built one after another have, get a
      name of their own in the vote: "Dinner at Slate Kitchen" (`forVote`).
    - What it costs: "Build another one" is an ordinary plan, and only a tap
      starts it. A card's photo has the same address as on the home page, and
      our server keeps it for an hour.
    - An open page asks for the counts every 20 seconds while it is on screen,
      and stops after a quarter of an hour.
    - The chat preview asks "Friday: which one?" with the day from our server.
      It has its own copy of `dayName` (`api/quest-og.js`).
    - **The server goes live before the site.** Without `/api/vote` the panel
      says votes aren't open yet. A Vercel preview has no backend, so it
      cannot show a vote.
45. **The card on a plan (Dec 2026).** Under a plan's facts sits one card: the
    dumpling, one line about this plan, and a button for each way to have it
    different. It took the place of five black hint boxes, the "Change plan"
    and "Shuffle stops" chips, the "What can I do here?" link, and the
    sentence of ours that listed the stops. Frontend only:
    `components/PlanCard.tsx`, the line in `lib/planLine.ts`.
    - **The line says only what the page has below it**: how far apart the
      stops are, then how late the last one is open. A place that closes soon
      after the visit goes first, and one that is shut for part of it (after an
      edit) becomes "Check the park's hours". No model writes it.
    - **No opening hours on a day they may not count**: a day that is over, and
      the four days in `specialDay`. They are the usual ones of that weekday.
    - A place is called by its type ("the café"), if that word is true of every
      place of the type and only one stop has it; else by its short name, else
      by its number. A new type in the planner needs a word in `BY_TYPE`, or it
      goes by name.
    - **What the server puts before our sentence stays**, as a note under the
      card (`introParts` in `lib/narrative.ts`). So do a creator's, a model's
      and the ready-made plans' own words, where they always were. A plan that
      has its own words and cannot be drawn again has no card.
    - **The buttons are there only while the page has the request** the plan
      came from (`state.request`), and not once it is in progress. A shared, a
      saved and a hand-made plan have the line alone.
    - Cheaper asks for one budget below what the plan came out as, and Later
      start for an hour after its first stop (`lib/planOptions.ts`). Each tap
      builds a plan: 2 to 5 Google searches.
    - **A plan that is not what was asked for is not opened.** Cheaper that
      finds the same places, or a dearer plan, says so and goes away. Without
      prices on both, the new plan opens and is not called cheaper.
    - **Shuffle names the places on screen as ones to avoid** (`placesToAvoid`
      in `lib/questHistory.ts`). With a new seed alone, the same places came
      back 27 times in 100 on saved answers for seven real areas; now never
      there, and 1 time in 4 in made-up small towns, which have no others.
    - A plan drawn again shows at once and from its top, without "Loading
      quest…" in between (`openPlan` in `QuestPage.tsx`; the page is keyed by
      the quest's id).
    - The dumpling moves when a plan arrives and while one is looked for, and
      otherwise keeps still.

45. **Places that go together (Dec 2026).** Two faults a local would laugh at,
    both in plans from the live site on 26 December. Server only.
    - **One brand once.** A date had coffee at one Cafe Niloufer and dessert at
      another. A plan now visits one outlet of a name (`same_brand` in
      `quest_templates.py`, `another_outlet` in `quest_generator.py`). Names are
      compared without the words for the area and the kind of place. Sights
      are not brands: a fort and its museum are two places. Swaps and added
      stops list other brands first.
    - **No dinner at a yoga centre.** A New Year's Eve with friends began with
      dinner at Isha Life, then a bar. From 5 pm, a date or a group of friends
      is not sent to eat or drink at a place Google also calls a yoga studio or
      a wellness centre (`_wrong_for_the_night`). By day, alone or with family
      it is a place to eat like any other.
    - Both give way when nothing else fits, so no stop is lost, and neither
      costs a search of its own. Tests: `backend/tests/test_places_together.py`.

---

## 3. Current state & known quirks (verify, don't assume)

- **Production is healthy** (last verified 20 Nov 2026, at the API level
  on Cloud Run revision `moodyeat-api-00004-sm7`, deployed that day with
  the multi-city backend: curated lists for all three cities and their
  other names, a curated quest by id, a generated quest, location
  suggestions leaning to a position, a place photo, a share-store lookup,
  and CORS from www.moodyeat.in. The frontend for it ships when
  Arpi1404/Moody_Eat#5 merges. Previous revision, for a rollback:
  `moodyeat-api-00003-xr7`).
- **Local dev works again** (verified 14 Nov 2026): the Google key in
  `backend/.env` returns Places data. Start the API from `backend/` with
  `.venv/bin/python -m uvicorn main:app --port 8000` — the venv's own
  `uvicorn` launcher points at the folder the venv was created in and
  fails. With `ALLOWED_ORIGINS` unset in the shell, CORS allows the local
  dev ports (5500, 5173, 3000); `frontend/.env.local` points at :8000.
- **Search Console**: domain property verified, sitemap submitted 14 Jul,
  status "Couldn't fetch" = normal first-crawl lag. Sitemap confirmed live
  (200) at https://www.moodyeat.in/sitemap.xml.
- **Sentry**: code ships ready; activates only when `SENTRY_DSN` is set on
  the Cloud Run service. It was not set as of 14 Nov 2026, so errors are
  not being reported anywhere.
- **Google billing**: `priceRange` in the field mask may bill searchNearby
  at a higher SKU tier — watch the first weeks. A billing alert is
  recommended (see next steps).
- **Curated snapshot**: `frontend/scripts/curated-snapshot.json` must be
  refreshed after editing anything under `backend/curated/`
  (`cd backend && python -m scripts.export_curated`), or guide pages go
  stale.
- **Borderline curated ratings**: Hotel Shadab, Nimrah, Paradise
  (Hyderabad) and Airlines Hotel (Bangalore) sit at exactly 4.0, COMO
  (Gurgaon) at 4.1 — the first to fail `verify_curated` if they dip.
- **12 backend test warnings** are just `datetime.utcnow()` deprecation in
  models — known, harmless, fix opportunistically.

### Commands
```
# backend tests (201)         # frontend
cd backend                     cd frontend
venv\Scripts\python -m pytest  npm run build   # also generates dist/guides/
                               npm run lint    # must stay at 0 problems
```

---

## 4. Next steps (agreed with the owner — do these)

### Tier 1 — highest value
1. ~~**Short links + quest store + per-quest OG previews.**~~ **DONE
   (15 Jul 2026, see item 9 above).** Owner attached the Railway volume at
   `/data`. Remaining nice-to-have: a *rendered OG image* per quest (the
   preview currently reuses the static brand image with per-quest
   title/description text; a @vercel/og card with the stop list would pop
   more in WhatsApp).
2. ~~**Creator-named quests.**~~ **DONE (15 Jul 2026, see item 10 above).**
3. ~~**Pure-veg filter.**~~ Shipped 15 Jul 2026, **removed Nov 2026** (see
   item 11 above for why and what a rebuild should key on).

### Tier 2 — engagement
4. **"Free right now" mode** — one tap: geolocation + current time as day
   part → instant quest, zero questions.
5. **Completion streaks/badges** — journal already records completions;
   surface streaks ("3 quests done 🔥"). Cheap retention for an IG-native
   audience; pairs with the variety feature.

### Tier 3 — ops hardening (cheap, mostly one-time)
6. **GitHub Actions CI** — pytest + frontend build/lint on every PR (owner
   now merges PRs; nothing gates them today).
7. **Schedule `backend/scripts/verify_curated.py`** weekly (GitHub Action)
   so closed/degraded curated venues get flagged before users or Google
   notice. It had silently stopped working (legacy API) and one curated
   stop had closed by the time anyone looked — worth doing now that there
   are 55 stops across three cities.
8. **Google Cloud billing alert** (owner action, ~5 min, no code).
9. **Uptime monitoring** on the Cloud Run backend (UptimeRobot free tier).

### Deliberately NOT doing (gates from ROADMAP.md still apply)
- A fourth curated city before the three live ones show demand
  (`curated_city_shown` / `curated_quest_tapped` by city). Curated content
  doesn't copy-paste. (The original one-city gate was lifted by the owner
  in Nov 2026.)
- Accounts/cross-device sync before users ask; localStorage is fine.
- Paid ads before the share loop proves out organically.
- Stop-type composition UI (works against the one-tap pitch).

---

## 5. Working conventions this project expects

- **Verify before claiming.** This owner checks. Test against production
  when local is broken; state exactly what was and wasn't verified.
- **Quality bar**: every change lands with backend tests + clean
  `npm run lint` + a real browser walkthrough of the affected flow
  (screenshots/text-dump proof). 61 tests passing and 0 lint problems is
  the baseline — don't regress it.
- **Fail-open for enrichments**: weather, price data, hours — a missing
  signal must never block or empty a plan. Follow the existing last-resort
  fallback patterns in `_pick_viable_candidate`.
- **Protect the one-tap pitch** (from ROADMAP.md): every new builder input
  must justify itself; prefer smart defaults over questions.
- **Commit style**: imperative subject, body explains the why, trailer
  `Co-Authored-By: Claude <model> <noreply@anthropic.com>` when
  agent-authored. Commit directly to `main` (owner's convention), rebase on
  `origin/main` before pushing (the owner merges PRs from GitHub too).
- **Frontend/backend must stay in lockstep on shared math**: the travel
  model in `lib/questBuild.ts` mirrors `quest_generator.py` constants
  (walk 80 m/min, drive 350 m/min, 1.4 km walk threshold, dwell minutes per
  category, day-part start times, INR level bands). Change one → change both.
