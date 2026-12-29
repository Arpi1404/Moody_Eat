// Schedule math shared by the quest page (swap/reorder) and the custom quest
// builder. Mirrors the backend travel model (quest_generator.py) so
// client-side recomputes match what the generator would have produced.

import type { PlaceItem } from '../api'
import { chargesInRupees } from './country'
import { tidyText } from './creatorText'
import { isNoJoke } from './museumNames'
import type {
  CardKey,
  CostEstimate,
  DayPart,
  Occasion,
  Quest,
  Stop,
  StopAlternative,
  StopCategory,
  StopMove,
  TravelMode,
} from '../types/quest'

// ── Time helpers ──────────────────────────────────────────────────────────────

export function toMinutes(hhmm: string): number {
  const [hStr, mStr] = hhmm.split(':')
  return parseInt(hStr, 10) * 60 + parseInt(mStr, 10)
}

export function addMinutes(hhmm: string, minutes: number): string {
  const total = toMinutes(hhmm) + minutes
  const day = 24 * 60
  const wrapped = ((total % day) + day) % day
  const h = Math.floor(wrapped / 60)
  const m = wrapped % 60
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:00`
}

export function durationMinutes(start: string, end: string): number {
  let delta = toMinutes(end) - toMinutes(start)
  if (delta < 0) delta += 24 * 60
  return delta
}

export function questDuration(stops: Stop[]): number {
  if (stops.length === 0) return 0
  return durationMinutes(
    stops[0].time_block_start,
    stops[stops.length - 1].time_block_end,
  )
}

// ── Travel model (mirrors backend) ────────────────────────────────────────────

const WALK_M_PER_MIN = 80
const DRIVE_M_PER_MIN = 350
// Straight-line metres; the walk along real streets is longer.
const WALK_THRESHOLD_M = 800

export function haversineM(
  lat1: number,
  lng1: number,
  lat2: number,
  lng2: number,
): number {
  const R = 6_371_000
  const rad = (d: number) => (d * Math.PI) / 180
  const dLat = rad(lat2 - lat1)
  const dLng = rad(lng2 - lng1)
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(dLng / 2) ** 2
  return 2 * R * Math.asin(Math.sqrt(Math.min(1, a)))
}

export function travelLeg(
  from: Stop,
  to: Stop,
): { minutes: number; mode: TravelMode } {
  const dist = haversineM(from.place.lat, from.place.lng, to.place.lat, to.place.lng)
  if (dist <= WALK_THRESHOLD_M) {
    return { minutes: Math.max(1, Math.round(dist / WALK_M_PER_MIN)), mode: 'walking' }
  }
  return { minutes: Math.max(1, Math.round(dist / DRIVE_M_PER_MIN)), mode: 'driving' }
}

type Leg = { minutes: number; mode: TravelMode }

const dwellOf = (stop: Stop): number =>
  durationMinutes(stop.time_block_start, stop.time_block_end)

/** The stop from another time on, for as long as before. */
const startingAt = (stop: Stop, start: string): Stop => ({
  ...stop,
  time_block_start: start,
  time_block_end: addMinutes(start, dwellOf(stop)),
})

// Re-time a stop list: each stop keeps its dwell and the first stop's start
// anchors the chain. `legFor` says how long each hop takes; by default every
// one is worked out from geometry, which is right for a quest being assembled.
// An edit passes keptLegs() instead, timedIn() for what another start does to a
// stop, and the start that whatever is first now gets.
export function rescheduleStops(
  stops: Stop[],
  legFor: (from: Stop, to: Stop) => Leg = travelLeg,
  timed: (stop: Stop, start: string, isLast: boolean) => Stop = startingAt,
  startsAt: string = stops[0].time_block_start,
): Stop[] {
  let start = startsAt
  for (let i = 0; i < stops.length; i += 1) {
    if (i > 0) {
      const leg = legFor(stops[i - 1], stops[i])
      stops[i - 1] = {
        ...stops[i - 1],
        travel_to_next_minutes: leg.minutes,
        travel_mode: leg.mode,
      }
      start = addMinutes(stops[i - 1].time_block_end, leg.minutes)
    }
    stops[i] = timed(stops[i], start, i === stops.length - 1)
  }
  const last = stops.length - 1
  stops[last] = { ...stops[last], travel_to_next_minutes: null, travel_mode: null }
  return stops
}

// ── Editing a quest ───────────────────────────────────────────────────────────

/** The most stops a quest can be built up to. Mirrors _MAX_QUEST_STOPS in
 * backend/routes.py. */
export const MAX_STOPS = 4

/** What makes a stop the same stop from one version of a quest to the next. */
const stopKey = ({ place }: Stop): string =>
  place.provider_id || `${place.name}|${place.lat}|${place.lng}`

/** Two stops that were already next to each other, in either order, keep the
 * travel time and mode the quest had between them. Only the hops an edit
 * creates are worked out afresh. Hand-made quests write these by hand, and a
 * straight line cannot tell how a walk really goes. */
function keptLegs(before: Stop[]): (from: Stop, to: Stop) => Leg {
  const stored = new Map<string, Leg>()
  for (let i = 0; i + 1 < before.length; i += 1) {
    const { travel_to_next_minutes: minutes, travel_mode: mode } = before[i]
    if (minutes == null || mode == null) continue
    stored.set(JSON.stringify([stopKey(before[i]), stopKey(before[i + 1])]), {
      minutes,
      mode,
    })
  }
  return (from, to) =>
    stored.get(JSON.stringify([stopKey(from), stopKey(to)])) ??
    stored.get(JSON.stringify([stopKey(to), stopKey(from)])) ??
    travelLeg(from, to)
}

type TimeBlock = { start: string; end: string }

/** The times a stop was planned with: its own, or those an edit moved it from. */
const plannedBlock = (stop: Stop): TimeBlock =>
  stop.time_block_planned ?? {
    start: stop.time_block_start,
    end: stop.time_block_end,
  }

/** Whether someone there at these times is there when the year turns. */
const isCountdown = (quest: Quest, { start, end }: TimeBlock): boolean =>
  !!quest.outing_date?.endsWith('-12-31') && toMinutes(end) < toMinutes(start)

/** A bar that a plan of ours stays at because the night ends there: longer than
 * a bar usually takes, or until the year has turned (_held_for_midnight in
 * backend/quest_generator.py). A quest made by hand means the times it has. */
function isLongStay(quest: Quest, stop: Stop): boolean {
  const planned = plannedBlock(stop)
  return (
    quest.origin === 'generated' &&
    stop.category === 'bar' &&
    (durationMinutes(planned.start, planned.end) > DWELL_BY_CATEGORY.bar ||
      isCountdown(quest, planned))
  )
}

/** What an edit that has a stop begin at `start` does to it: it takes as long
 * as before. Only a long stay at a bar goes by the clock instead, and always by
 * the times it was planned with, so an edit and its opposite change nothing. It
 * ends then at the latest: a stop added before it does not keep people there
 * past closing time. And it gets longer only to be there at midnight still, when
 * what came before it is gone. */
const timedIn =
  (quest: Quest) =>
  (stop: Stop, start: string, isLast: boolean): Stop => {
    const usual = DWELL_BY_CATEGORY.bar
    // One that something was moved behind stays short until it is last again.
    const isCutShort = !isLast && dwellOf(stop) === usual
    if (!isLongStay(quest, stop) || isCutShort) return startingAt(stop, start)

    const { time_block_planned: planned = plannedBlock(stop), ...rest } = stop
    const day = 24 * 60
    // Later than planned, or earlier when negative: never by half a day.
    const later =
      ((toMinutes(start) - toMinutes(planned.start) + 1.5 * day) % day) - day / 2
    const wholeStay = durationMinutes(planned.start, planned.end)
    const left = wholeStay - (isCountdown(quest, planned) ? later : Math.max(later, 0))
    const stay = Math.max(left, usual)
    const isAsPlanned = later === 0 && stay === wholeStay
    return {
      ...rest,
      time_block_start: start,
      time_block_end: addMinutes(start, stay),
      ...(isAsPlanned ? {} : { time_block_planned: planned }),
    }
  }

/** A bar that something now follows which came before it: people are there for
 * as long as a bar usually takes. Kept at three hours, the bar of a New Year's
 * Eve that someone moved to the front put dinner at eleven. */
const cutShort = (quest: Quest, stop: Stop): Stop =>
  isLongStay(quest, stop)
    ? {
        ...stop,
        time_block_end: addMinutes(stop.time_block_start, DWELL_BY_CATEGORY.bar),
        time_block_planned: plannedBlock(stop),
      }
    : stop

/** The notes about distance that _why() in backend/quest_generator.py writes
 * into why_this_place. Each describes the leg from the stop before. */
const DISTANCE_NOTES = [
  'just a short walk away',
  'an easy walk from the previous stop',
  'a quick ride from the previous stop',
  'a longer ride from the previous stop',
]

function withoutDistanceNote(stop: Stop): Stop {
  // Words someone typed are never edited, even if they read like one of ours.
  if (stop.note_by_creator) return stop
  const parts = stop.why_this_place.replace(/\.$/, '').split(', ')
  const kept = parts.filter((part) => !DISTANCE_NOTES.includes(part.toLowerCase()))
  if (kept.length === parts.length) return stop
  const line = kept.join(', ')
  return { ...stop, why_this_place: line && `${line[0].toUpperCase()}${line.slice(1)}.` }
}

// How an automatic line could open until 24 December 2026.
const SAYS_NOTHING =
  /^(Rated \d(\.\d)?★ by locals( — your hand-picked stop)?|Hand-picked by you|A solid local choice)(, |\. ?|$)/

/** Why a stop was picked, as it is shown under its name and rating, or '' when
 * there is nothing to add to them. Plans saved or shared before we stopped
 * writing "Rated 4.4★ by locals" right under "★ 4.4" still have it. */
export function stopLine(stop: Pick<Stop, 'why_this_place' | 'note_by_creator'>): string {
  if (stop.note_by_creator) return stop.why_this_place
  const line = stop.why_this_place.replace(SAYS_NOTHING, '')
  return line && line[0].toUpperCase() + line.slice(1)
}

/** "A short walk away" only holds while the stop before stays the same. A stop
 * that is new to the quest keeps its note: it was written for the stop it now
 * follows. A first stop has nothing before it, so it never keeps one. */
function dropStaleDistanceNotes(before: Stop[], after: Stop[]): Stop[] {
  const previousBefore = new Map(
    before.map((stop, i) => [stop.place.provider_id, before[i - 1]?.place.provider_id]),
  )
  return after.map((stop, i) => {
    const id = stop.place.provider_id
    const unchanged =
      i > 0 &&
      (!previousBefore.has(id) ||
        previousBefore.get(id) === after[i - 1].place.provider_id)
    return unchanged ? stop : withoutDistanceNote(stop)
  })
}

/** Per-person totals, summed as the generator sums them: a stop with no
 * estimate adds nothing. A quest that had no total (the hand-made ones carry
 * no prices at all) only gains one once every stop has an estimate, so one new
 * stop's price is never shown as the price of the whole outing. */
function editedTotals(
  before: Quest,
  stops: Stop[],
): { min: number | null; max: number | null } {
  const priced = stops.filter((s) => s.est_cost_per_person_min_inr != null)
  const hadTotal = before.est_total_per_person_min_inr != null
  // Rupees only: abroad, the page adds up the stops' own prices.
  if (!stops.every((s) => chargesInRupees(s.place))) return { min: null, max: null }
  if (priced.length === 0 || (!hadTotal && priced.length < stops.length)) {
    return { min: null, max: null }
  }
  return {
    min: priced.reduce((sum, s) => sum + (s.est_cost_per_person_min_inr ?? 0), 0),
    max: priced.reduce((sum, s) => sum + (s.est_cost_per_person_max_inr ?? 0), 0),
  }
}

/** The quest with an already-timed stop list: why-lines, length and totals
 * follow it. */
function withTimedStops(quest: Quest, timed: Stop[]): Quest {
  const stops = dropStaleDistanceNotes(quest.stops, timed)
  const totals = editedTotals(quest, stops)
  return {
    ...quest,
    stops,
    total_duration_minutes: questDuration(stops),
    est_total_per_person_min_inr: totals.min,
    est_total_per_person_max_inr: totals.max,
  }
}

/** The quest with a new stop list, re-timed from its first stop, which starts
 * at `startsAt`. Everything an edit can change is recomputed here except the
 * narrative, which the quest page owns. Hops between stops that were already
 * neighbours are left as they were. */
export function withStops(
  quest: Quest,
  stops: Stop[],
  startsAt: string = stops[0].time_block_start,
): Quest {
  const timed = rescheduleStops(
    [...stops],
    keptLegs(quest.stops),
    timedIn(quest),
    startsAt,
  )
  return withTimedStops(quest, timed)
}

/** The quest with the stop at `from` moved to `to`. Whatever lands first keeps
 * the quest's start time. */
export function reorderStops(quest: Quest, from: number, to: number): Quest {
  if (from === to || to < 0 || to >= quest.stops.length) return quest
  const stops = [...quest.stops]
  const [moved] = stops.splice(from, 1)
  stops.splice(to, 0, moved)
  // The ones with a stop after them that they used to come after.
  const passed = from > to ? [moved] : quest.stops.slice(from + 1, to + 1)
  return withStops(
    quest,
    stops.map((stop) => (passed.includes(stop) ? cutShort(quest, stop) : stop)),
    quest.stops[0].time_block_start,
  )
}

/** The same quest without one stop. A quest keeps at least one, so removing the
 * only stop returns the quest unchanged. */
export function removeStop(quest: Quest, index: number): Quest {
  if (quest.stops.length <= 1 || index < 0 || index >= quest.stops.length) {
    return quest
  }
  const rest = quest.stops.filter((_, i) => i !== index)
  if (index === rest.length) {
    // The last stop: nothing before it moves. The one that is last now can be a
    // bar that gets its long stay back.
    const last = rest[index - 1]
    rest[index - 1] = {
      ...timedIn(quest)(last, last.time_block_start, true),
      travel_to_next_minutes: null,
      travel_mode: null,
    }
    return withTimedStops(quest, rest)
  }
  return withStops(quest, rest, quest.stops[0].time_block_start)
}

// Mirrors OUTDOOR_TYPES in backend/services/weather_service.py.
const OUTDOOR_TYPES = ['park', 'zoo', 'amusement_park']

/** The generator's rain note says the plan was kept indoors, which stops being
 * true once someone adds somewhere outdoors. The forecast still stands. */
function withHonestRainNote(quest: Quest, added: Stop): Quest {
  const outdoors = added.place.types?.some((t) => OUTDOOR_TYPES.includes(t))
  if (!quest.weather_note || !outdoors) return quest
  return { ...quest, weather_note: 'Rain looks likely around your start time.' }
}

/** The quest with the stop at `index` replaced. */
export function replaceStop(quest: Quest, index: number, stop: Stop): Quest {
  const next = withTheCardsMove(quest, index, stop)
  const stops = quest.stops.map((current, i) => (i === index ? next : current))
  return withHonestRainNote(withStops(quest, stops), next)
}

/** The quest with `stop` added right after the stop at `index`. */
export function insertStopAfter(quest: Quest, index: number, stop: Stop): Quest {
  const stops = [
    ...quest.stops.slice(0, index + 1),
    stop,
    ...quest.stops.slice(index + 1),
  ]
  return withHonestRainNote(withStops(quest, stops), stop)
}

/** Options for the swap sheet, each with the minutes it really adds. The server
 * counts on every later stop moving along. A long stay at a bar does not: it
 * takes the minutes up, and the night ends when it did. */
export function optionsWithMinutes(
  quest: Quest,
  index: number,
  adding: boolean,
  options: StopAlternative[],
): StopAlternative[] {
  const later = quest.stops.slice(index + 1)
  if (!later.some((stop) => isLongStay(quest, stop))) return options
  return options.map((option) => {
    const next = (adding ? insertStopAfter : replaceStop)(quest, index, option)
    const minutes = next.total_duration_minutes - quest.total_duration_minutes
    return { ...option, delta: { ...option.delta, time_change_minutes: minutes } }
  })
}

// ── Custom quest assembly ─────────────────────────────────────────────────────

// Mirrors backend _DWELL (minutes per stop category).
const DWELL_BY_CATEGORY: Record<StopCategory, number> = {
  restaurant: 60,
  bar: 45,
  cafe: 40,
  activity: 60,
  attraction: 30,
  other: 30,
}

/** Google's types for places to play. Mirrors PLAY_TYPES in backend/models.py. */
const PLAY_TYPES = new Set([
  'bowling_alley',
  'amusement_center',
  'video_arcade',
  'go_karting_venue',
  'miniature_golf_course',
  'paintball_center',
  'adventure_sports_center',
  'ice_skating_rink',
  'karaoke',
  'comedy_club',
  'amusement_park',
  'water_park',
  'roller_coaster',
  'ferris_wheel',
  'skateboard_park',
  'cycling_park',
  'off_roading_area',
])

const CATEGORY_BY_TYPE: Record<string, StopCategory> = {
  ...Object.fromEntries([...PLAY_TYPES].map((t) => [t, 'activity' as StopCategory])),
  indoor_playground: 'activity',
  art_studio: 'activity',
  restaurant: 'restaurant',
  meal_takeaway: 'restaurant',
  cafe: 'cafe',
  bakery: 'cafe',
  bar: 'bar',
  night_club: 'bar',
  park: 'attraction',
  tourist_attraction: 'attraction',
  museum: 'attraction',
  art_gallery: 'attraction',
  zoo: 'attraction',
  aquarium: 'attraction',
  movie_theater: 'activity',
  shopping_mall: 'activity',
  stadium: 'activity',
  spa: 'activity',
  book_store: 'other',
  library: 'other',
}

/** The tag that decides what sort of stop a place makes: what Google says it
 * mainly is when we know that type, else the first of its tags that we know.
 * So a cafe with an arcade stays a cafe, and an arcade with a cafe does not
 * become one. */
function decidingType(place: PlaceItem): string | undefined {
  return [place.primary_type, ...(place.types ?? [])].find(
    (t): t is string => t != null && t in CATEGORY_BY_TYPE,
  )
}

/** Google's broad types for a place with courts. Mirrors COURT_TYPES in
 * backend/models.py. */
const COURT_TYPES = new Set([
  'sports_complex',
  'sports_club',
  'athletic_field',
  'sports_activity_location',
  'tennis_court',
])

export function categoryForPlace(place: PlaceItem): StopCategory {
  // A racket club is often also tagged gym or cafe: what Google says it mainly
  // is decides first, and only a place that nothing else describes is taken
  // for a court from its other tags.
  if (place.primary_type && COURT_TYPES.has(place.primary_type)) return 'activity'
  const type = decidingType(place)
  if (type) return CATEGORY_BY_TYPE[type]
  return (place.types ?? []).some((t) => COURT_TYPES.has(t)) ? 'activity' : 'other'
}

/** Whether a place is a court by the same rule: it gets a booking note. */
function isCourt(place: PlaceItem): boolean {
  if (place.primary_type && COURT_TYPES.has(place.primary_type)) return true
  return (
    decidingType(place) === undefined &&
    (place.types ?? []).some((t) => COURT_TYPES.has(t))
  )
}

/** A film outlasts the other activities. Mirrors FILM_MINUTES in
 * backend/models.py. */
export const FILM_MINUTES = 150

// Mirrors backend _DAY_PART_START.
const DAY_PART_START: Record<DayPart, string> = {
  morning: '10:00',
  afternoon: '13:00',
  evening: '17:30',
  night: '20:00',
}

// Mirrors backend PRICE_LEVEL_BANDS_INR for places with only a price level.
const LEVEL_BANDS_INR: Record<number, [number, number]> = {
  0: [0, 0],
  1: [100, 350],
  2: [350, 900],
  3: [900, 1800],
  4: [1800, 3500],
}

function estBand(place: PlaceItem): { min: number; max: number; source: string } | null {
  if (!chargesInRupees(place)) return null
  if (place.price_range_start_inr != null || place.price_range_end_inr != null) {
    const lo = place.price_range_start_inr ?? place.price_range_end_inr!
    const hi = place.price_range_end_inr ?? place.price_range_start_inr!
    return { min: lo, max: hi, source: 'google_price_range' }
  }
  if (place.price_level != null) {
    const band = LEVEL_BANDS_INR[Math.max(0, Math.min(4, place.price_level))]
    return { min: band[0], max: band[1], source: 'google_price_level' }
  }
  return null
}

/** The line under a place someone picked themselves: they know why. */
const whyLine = (place: PlaceItem): string =>
  isCourt(place) ? 'Call ahead to book a court.' : ''

/** How long a place found by searching takes. Mirrors _swap_dwell in
 * backend/routes.py: the same sort of stop keeps the time the old one had, a
 * different sort takes its own, and a film is never cut short. */
function searchedDwell(place: PlaceItem, replaced: Stop | null): number {
  const category = categoryForPlace(place)
  const film = decidingType(place) === 'movie_theater'
  const usual = film ? FILM_MINUTES : DWELL_BY_CATEGORY[category]
  if (!replaced) return usual
  const wasFilm =
    replaced.category === 'activity' &&
    Boolean(replaced.place.types?.includes('movie_theater'))
  if (film !== wasFilm || replaced.category !== category) return usual
  const had = durationMinutes(replaced.time_block_start, replaced.time_block_end)
  return film ? Math.max(had, FILM_MINUTES) : had || usual
}

/** Whether what there is to do at a stop of a card's quest can be done at a
 * place someone chose for it. As MOVE_ALSO_AT in backend/quest_cards.py: a bill
 * can be guessed anywhere that brings one, a book is only picked in a
 * bookshop. */
function moveWorksAt(move: StopMove, place: PlaceItem): boolean {
  const sort = categoryForPlace(place)
  const table = sort === 'cafe' || sort === 'bar' || sort === 'restaurant'
  const types = [place.primary_type, ...(place.types ?? [])]
  const has = (kind: RegExp) => types.some((type) => type != null && kind.test(type))
  const sweet = has(/^(dessert|ice_cream|chocolate|donut|pastry|candy|confectionery|acai)_/)
  switch (move) {
    case 'pick_a_book':
      return !table && (has(/^book_store$/) || /\bbook/i.test(place.name))
    case 'play_for_it':
      return (
        isCourt(place) ||
        has(/^(bowling_alley|video_arcade|amusement_center|miniature_golf_course|go_karting_venue|paintball_center)$/) ||
        /\b(snooker|billiards?|bowling|pool (club|hall|lounge|parlou?r|tables?))\b/i.test(place.name)
      )
    case 'fake_tour':
      return (
        !table &&
        !isNoJoke(place.name) &&
        !has(/(temple|mosque|church|synagogue|shrine|worship|cemetery)$/) &&
        (has(/museum$|^art_gallery$/) || /\b(museum|gallery)\b/i.test(place.name))
      )
    case 'order_meal':
      // A pizzeria that is also tagged as a bar is sorted as one.
      return sort === 'restaurant' || /(^|_)restaurant$/.test(place.primary_type ?? '')
    case 'order_drinks':
    case 'play_at_the_table':
      return sort === 'cafe' || sort === 'bar'
    case 'two_spoons':
      return sort === 'cafe' || sweet
    default:
      return table || sweet
  }
}

/** What each card is about. */
const MAIN_MOVES: Record<CardKey, readonly StopMove[]> = {
  blind_order: ['order_meal', 'order_drinks'],
  one_book_each: ['pick_a_book'],
  loser_buys_dessert: ['play_for_it', 'play_at_the_table'],
  fake_museum_tour: ['fake_tour'],
}

/** A stop on its way into a quest made from a card. Once what the card is about
 * was swapped away, the next place where it can be done takes it up again:
 * without it the other stops have nothing to come back to. */
function withTheCardsMove(quest: Quest, index: number, stop: Stop): Stop {
  const main = Object.entries(MAIN_MOVES).find(([card]) => card === quest.card)?.[1]
  if (!main || stop.move) return stop
  const left = quest.stops.some((other, i) => i !== index && other.move && main.includes(other.move))
  const move = left ? undefined : main.find((one) => moveWorksAt(one, stop.place))
  return move ? { ...stop, move } : stop
}

/** A place someone searched for, as an option for the swap sheet: in place of
 * the stop at `index`, or added right after it. The search answers with plain
 * places, so what the server works out for its own suggestions (times, price,
 * what changes) is worked out here in the same way. */
export function searchedOption(
  quest: Quest,
  index: number,
  adding: boolean,
  place: PlaceItem,
): StopAlternative {
  const current = quest.stops[index]
  const replaced = adding ? null : current
  const before = adding ? current : quest.stops[index - 1]
  const after = quest.stops[index + 1]
  const dwell = searchedDwell(place, replaced)
  const band = estBand(place)
  const stop: Stop = {
    place,
    category: categoryForPlace(place),
    time_block_start: current.time_block_start,
    time_block_end: current.time_block_end,
    travel_to_next_minutes: null,
    travel_mode: null,
    why_this_place: whyLine(place),
    est_cost_per_person_min_inr: band?.min ?? null,
    est_cost_per_person_max_inr: band?.max ?? null,
    price_source: band?.source ?? null,
    ...(replaced?.move && moveWorksAt(replaced.move, place) && { move: replaced.move }),
  }

  const minutes = (from?: Stop, to?: Stop) =>
    from && to ? travelLeg(from, to).minutes : 0
  const metres = (from?: Stop, to?: Stop) =>
    from && to
      ? haversineM(from.place.lat, from.place.lng, to.place.lat, to.place.lng)
      : 0
  // The hop onwards from the current stop, as the quest has it.
  const onward = after
    ? (current.travel_to_next_minutes ?? minutes(current, after))
    : 0
  const minutesNow = replaced
    ? minutes(before, replaced) +
      durationMinutes(replaced.time_block_start, replaced.time_block_end) +
      onward
    : onward
  const metresNow = replaced
    ? metres(before, replaced) + metres(replaced, after)
    : metres(before, after)

  const start = before
    ? addMinutes(before.time_block_end, minutes(before, stop))
    : current.time_block_start
  const leg = after ? travelLeg(stop, after) : null
  const cost = band && (band.min + band.max) / 2
  const oldMin = current.est_cost_per_person_min_inr
  const oldMax = current.est_cost_per_person_max_inr
  const oldCost = oldMin != null && oldMax != null ? (oldMin + oldMax) / 2 : null

  return {
    ...stop,
    time_block_start: start,
    time_block_end: addMinutes(start, dwell),
    travel_to_next_minutes: leg?.minutes ?? null,
    travel_mode: leg?.mode ?? null,
    delta: {
      cost_change: adding
        ? Math.round(cost ?? 0)
        : cost != null && oldCost != null
          ? Math.round(cost - oldCost)
          : 0,
      time_change_minutes:
        minutes(before, stop) + dwell + (leg?.minutes ?? 0) - minutesNow,
      distance_change_meters: Math.round(
        metres(before, stop) + metres(stop, after) - metresNow,
      ),
    },
  }
}

function customNarrative(names: string[], occasion: Occasion, area: string): string {
  const where = area ? ` in ${area}` : ''
  if (names.length === 1) {
    return `A custom ${occasion} plan${where}, anchored around ${names[0]}.`
  }
  const mid = names.slice(0, -1).join(', ')
  return `A custom ${occasion} plan${where}: starting at ${mid}, then finishing at ${names[names.length - 1]}.`
}

function costTierFromTotal(midTotal: number | null): CostEstimate {
  if (midTotal == null) return 'mid'
  if (midTotal <= 700) return 'cheap'
  if (midTotal <= 2000) return 'mid'
  return 'splurge'
}

/** Abroad there is no rupee total to go by, so the budget is the middle of the
 * places' price levels. */
function costTierFromLevels(places: PlaceItem[]): CostEstimate {
  const levels = places.flatMap((place) => place.price_level ?? [])
  if (levels.length === 0) return 'mid'
  const middle = levels.reduce((sum, level) => sum + level, 0) / levels.length
  if (middle < 1.5) return 'cheap'
  return middle < 2.5 ? 'mid' : 'splurge'
}

export function buildCustomQuest(opts: {
  places: PlaceItem[]
  occasion: Occasion
  dayPart: DayPart
  area: string
  /** Optional creator display name — titles the quest "Priya's … Quest". */
  createdBy?: string
  /** The creator's own intro. Empty keeps the automatic one. */
  intro?: string
  /** The creator's notes by place id. A stop without one gets the
   * automatic line. */
  notes?: Record<string, string>
}): Quest {
  const { places, occasion, dayPart, area, createdBy } = opts
  const ownIntro = tidyText(opts.intro ?? '')
  const start = DAY_PART_START[dayPart]

  // Lay stops out back-to-back from the day-part start, then let the shared
  // reschedule pass insert real travel legs between them.
  let cursor = `${start}:00`
  const initial: Stop[] = places.map((place) => {
    const category = categoryForPlace(place)
    const dwell =
      decidingType(place) === 'movie_theater'
        ? FILM_MINUTES
        : DWELL_BY_CATEGORY[category]
    const band = estBand(place)
    const note = tidyText(opts.notes?.[place.provider_id] ?? '')
    const stop: Stop = {
      place,
      category,
      time_block_start: cursor,
      time_block_end: addMinutes(cursor, dwell),
      travel_to_next_minutes: null,
      travel_mode: null,
      why_this_place: note || whyLine(place),
      note_by_creator: note ? true : null,
      est_cost_per_person_min_inr: band?.min ?? null,
      est_cost_per_person_max_inr: band?.max ?? null,
      price_source: band?.source ?? null,
    }
    cursor = stop.time_block_end
    return stop
  })
  const stops = rescheduleStops(initial)

  const inRupees = places.every(chargesInRupees)
  const priced = inRupees
    ? stops.filter((s) => s.est_cost_per_person_min_inr != null)
    : []
  const totalMin = priced.length
    ? priced.reduce((sum, s) => sum + (s.est_cost_per_person_min_inr ?? 0), 0)
    : null
  const totalMax = priced.length
    ? priced.reduce((sum, s) => sum + (s.est_cost_per_person_max_inr ?? 0), 0)
    : null
  const midTotal =
    totalMin != null && totalMax != null ? (totalMin + totalMax) / 2 : null

  const areaShort = area.split(',')[0].trim()
  const creator = createdBy?.trim() || null
  // "Priya" → "Priya's"; names already ending in s just get an apostrophe.
  const possessive = creator
    ? /s$/i.test(creator)
      ? `${creator}'`
      : `${creator}'s`
    : null
  const title = possessive
    ? `${possessive} ${areaShort || 'Custom'} Quest`
    : areaShort
      ? `My ${areaShort} Quest`
      : 'My Custom Quest'
  return {
    id: crypto.randomUUID(),
    title,
    occasion,
    stops,
    created_by: creator,
    origin: 'custom',
    total_duration_minutes: questDuration(stops),
    total_cost_estimate: inRupees
      ? costTierFromTotal(midTotal)
      : costTierFromLevels(places),
    est_total_per_person_min_inr: totalMin,
    est_total_per_person_max_inr: totalMax,
    narrative:
      ownIntro ||
      customNarrative(stops.map((s) => s.place.name), occasion, areaShort),
    narrative_by_creator: ownIntro ? true : null,
    created_at: new Date().toISOString(),
  }
}
