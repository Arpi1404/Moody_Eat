// What the card on a plan says about it: how far apart the stops are, and how
// late they are open. One line, and only from what the page has below it.
// Pure functions of a plan and a clock, so `npm test` can check them.

import type { Quest, Stop } from '../types/quest'
import { clockText, isoDay, shownTimes, specialDay, toMinutes } from './startTime'

/** The line in two parts: the first is what matters most, and set in bold. */
export interface PlanLine {
  lead: string
  rest: string
}

const DAY = 24 * 60

// ── What a stop is called ─────────────────────────────────────────────────────

const the = (word: string, types: string): [string, string][] =>
  types.split(' ').map((type) => [type, `the ${word}`])

/** By what Google says a place mainly is. Only words that fit every place of
 * that type: a "tourist attraction" can be anything, so it is not here. */
const BY_TYPE = new Map<string, string>([
  ...the('café', 'cafe coffee_shop coffee_roastery cat_cafe dog_cafe'),
  ...the('tea house', 'tea_house'),
  ...the('bakery', 'bakery pastry_shop cake_shop'),
  ...the('dessert place', 'dessert_shop dessert_restaurant'),
  ...the('ice cream place', 'ice_cream_shop'),
  ...the('bar', 'bar cocktail_bar lounge_bar wine_bar sports_bar hookah_bar bar_and_grill gastropub'),
  ...the('pub', 'pub irish_pub'),
  ...the('beer garden', 'beer_garden'),
  ...the('brewery', 'brewery brewpub'),
  ...the('club', 'night_club'),
  ...the('park', 'park city_park national_park state_park nature_preserve'),
  ...the('garden', 'garden botanical_garden'),
  ...the('beach', 'beach'),
  ...the('lake', 'lake'),
  ...the('river', 'river'),
  ...the('marina', 'marina'),
  ...the('square', 'plaza'),
  ...the('viewpoint', 'observation_deck scenic_spot'),
  ...the('zoo', 'zoo'),
  ...the('aquarium', 'aquarium'),
  ...the('planetarium', 'planetarium'),
  ...the('museum', 'museum art_museum history_museum'),
  ...the('gallery', 'art_gallery'),
  ...the('monument', 'monument'),
  ...the('landmark', 'historical_landmark cultural_landmark'),
  ...the('castle', 'castle'),
  ...the('theatre', 'performing_arts_theater'),
  ...the('bookshop', 'book_store'),
  ...the('library', 'library'),
  ...the('playground', 'playground'),
  ...the('mall', 'shopping_mall'),
  ...the('cinema', 'movie_theater'),
  ...the('bowling alley', 'bowling_alley'),
  ...the('arcade', 'video_arcade amusement_center'),
  ...the('comedy club', 'comedy_club'),
  ...the('karaoke bar', 'karaoke'),
  ...the('ice rink', 'ice_skating_rink'),
  ...the('go-kart track', 'go_karting_venue'),
  ...the('mini golf course', 'miniature_golf_course'),
  ...the('amusement park', 'amusement_park'),
  ...the('water park', 'water_park'),
])

/** For a place that Google gives no type. */
const BY_CATEGORY: Partial<Record<Stop['category'], string>> = {
  cafe: 'the café',
  bar: 'the bar',
}

/** Mirrors _meal_at in backend/services/place_blurbs_service.py, except late in
 * the afternoon, when nobody calls it lunch. */
function mealAt(start: string): string {
  const hour = Math.floor(toMinutes(start) / 60)
  if (hour >= 4 && hour < 11) return 'breakfast'
  if (hour >= 11 && hour < 16) return 'lunch'
  return hour >= 17 ? 'dinner' : 'the restaurant'
}

/** A drinks stop at a restaurant is no "bar", so its type goes first. */
function placeWord({ category, place }: Stop): string | undefined {
  if (category === 'restaurant') return 'the restaurant'
  return place.primary_type ? BY_TYPE.get(place.primary_type) : BY_CATEGORY[category]
}

/** "Toit" for "Toit - Brewpub, Indiranagar"; nothing when it is still long. */
function shortName(name: string): string | undefined {
  const short = name.split(/\s[-–—|·•:]\s|[,|(]/)[0].trim()
  return short.length >= 2 && short.length <= 24 ? short : undefined
}

interface StopWords {
  /** What they go there for: "dinner", "the park". */
  what: string
  /** The place, for its hours: "the restaurant", "the park". */
  where: string
}

/** What each stop is called in the line. One that nothing describes, or that is
 * the second café of the plan, goes by its name if that is short, and else by
 * its number, which is on its card and on the map. */
function stopWords(stops: Stop[]): StopWords[] {
  const words = stops.map((stop) => ({
    what: stop.category === 'restaurant' ? mealAt(shownTimes(stop).start) : placeWord(stop),
    where: placeWord(stop),
  }))
  return stops.map(({ place }, i) => {
    const own = (key: keyof StopWords): string => {
      const word = words[i][key]
      const alone = words.every((other, j) => j === i || other[key] !== word)
      return (alone && word) || shortName(place.name) || `stop ${i + 1}`
    }
    return { what: own('what'), where: own('where') }
  })
}

/** For the start of a sentence. A name is written as the place writes it. */
const opening = (word: string): string =>
  /^(the |stop \d|breakfast$|lunch$|dinner$)/.test(word)
    ? word[0].toUpperCase() + word.slice(1)
    : word

// ── How far apart the stops are ───────────────────────────────────────────────

/** "a 3 min walk", "an 8 min ride". */
function hop(minutes: number, walk: boolean): string {
  const article = /^(8|11$|18$)/.test(String(minutes)) ? 'an' : 'a'
  return `${article} ${minutes} min ${walk ? 'walk' : 'ride'}`
}

/** The way between the stops, or null when some of it is not known. */
function theWay(stops: Stop[], words: StopWords[]): PlanLine | null {
  const legs = stops.slice(0, -1).map((stop, i) => ({
    minutes: stop.travel_to_next_minutes ?? 0,
    walk: stop.travel_mode === 'walking',
    from: words[i].what,
    to: words[i + 1].what,
  }))
  if (legs.length === 0 || legs.some((leg) => !(leg.minutes > 0))) return null
  if (legs.length === 1) {
    const [leg] = legs
    return {
      lead: `${opening(leg.to)} is ${hop(leg.minutes, leg.walk)}`,
      rest: ` from ${leg.from}`,
    }
  }
  const longest = (some: typeof legs) =>
    some.reduce((most, leg) => (leg.minutes > most.minutes ? leg : most))
  const rides = legs.filter((leg) => !leg.walk)
  if (rides.length === 0) {
    return {
      lead: 'You can walk the whole way',
      rest: `, ${longest(legs).minutes} min at most between stops`,
    }
  }
  const { minutes, from, to } = longest(rides)
  return rides.length === 1
    ? { lead: `One ${minutes} min ride`, rest: `, from ${from} to ${to}, and the rest is on foot` }
    : { lead: `The longest ride is ${minutes} min`, rest: `, from ${from} to ${to}` }
}

// ── How late they are open ────────────────────────────────────────────────────

/** Nobody is sure which of the two "12pm" is. */
const closingTime = (hhmm: string): string => {
  const minutes = toMinutes(hhmm) % DAY
  return minutes === 0 ? 'midnight' : minutes === DAY / 2 ? 'noon' : clockText(hhmm)
}

interface Hours {
  opens: string | null
  /** null for a place that never closes. */
  closes: string | null
  /** Whether the visit fits: not at all, with little to spare, or easily. */
  room: 'none' | 'little' | 'some' | 'plenty'
}

function hoursOf(stop: Stop): Hours | null {
  const { opens_today, closes_today, open_24h_today } = stop.place
  const opens = opens_today ?? null
  if (open_24h_today) return { opens: null, closes: null, room: 'plenty' }
  if (!closes_today) return null
  const start = toMinutes(stop.time_block_start)
  const stay = (toMinutes(stop.time_block_end) - start + DAY) % DAY
  // Past midnight the clock starts again, for closing and for a late visit.
  const from = opens === null ? null : toMinutes(opens)
  const till = toMinutes(closes_today)
  const closing = till + (till <= (from ?? start) ? DAY : 0)
  const arriving = start + (from !== null && start < from ? DAY : 0)
  const left = closing - arriving
  // A night that ends at a bar is planned to last until it closes. Nobody is
  // late for that, so a long stay counts as an ordinary one.
  const needed = Math.min(stay, 60)
  const room =
    left < stay
      ? 'none'
      : left < needed + 30
        ? 'little'
        : left < needed + 60
          ? 'some'
          : 'plenty'
  return { opens, closes: closes_today, room }
}

/** Whether the hours we have are the ones that count. They are a place's usual
 * ones for the weekday of the plan: no use once that day is over, nor on the
 * four days when a holiday can change them (see lib/specialDays.ts). */
function hoursHold({ outing_date: day }: Quest, now: Date): boolean {
  const match = /^\d{4}-(\d{2})-(\d{2})$/.exec(day ?? '')
  // "YYYY-MM-DD" sorts as it reads.
  if (!match || match[0] < isoDay(now, 0)) return false
  return specialDay(Number(match[1]), Number(match[2])) === null
}

// ── The line ──────────────────────────────────────────────────────────────────

/** What to say about a plan, or null when it has no stops.
 *
 * A place that closes too soon goes first: it is what can spoil the evening.
 * Otherwise how far apart the stops are, then how late the last one is open.
 * `underway` leaves out the advice, which is about setting off. */
export function planLine(quest: Quest, now: Date, underway = false): PlanLine | null {
  const { stops } = quest
  if (stops.length === 0) return null
  const words = stopWords(stops)
  const way = theWay(stops, words)
  const hours = stops.map(hoursHold(quest, now) ? hoursOf : () => null)

  // After an edit: the plan builder itself never plans a closed place.
  const shut = hours.findIndex((each) => each?.room === 'none')
  if (shut >= 0) {
    const { opens, closes } = hours[shut]!
    const { start, end } = shownTimes(stops[shut])
    const listed = opens
      ? `open ${clockText(opens)} to ${closingTime(closes!)}`
      : `closing at ${closingTime(closes!)}`
    return {
      lead: `Check ${words[shut].where}'s hours`,
      rest: `: it's listed as ${listed}, and you'd be there ${clockText(start)} to ${clockText(end)}.`,
    }
  }

  const soon = hours.findIndex((each) => each?.room === 'little')
  if (soon >= 0) {
    const last = stops.length - 1
    let then = way ? ` ${way.lead}${way.rest}.` : ''
    if (way && stops.length === 2) {
      const { minutes, walk } = {
        minutes: stops[0].travel_to_next_minutes!,
        walk: stops[0].travel_mode === 'walking',
      }
      then =
        soon === last
          ? ` It's ${hop(minutes, walk)} from ${words[0].what}.`
          : ` ${way.lead} from there.`
    }
    return {
      lead: `${opening(words[soon].where)} closes at ${closingTime(hours[soon]!.closes!)}`,
      rest: `${underway ? '' : ', so start on time'}.${then}`,
    }
  }

  const last = hours[hours.length - 1]
  const { what, where } = words[words.length - 1]
  const open = last && (last.closes ? `open till ${closingTime(last.closes)}` : 'open 24 hours')
  const calm = last?.room === 'plenty' && !underway ? ', so no rush' : ''
  // Dinner can be "open till 11pm". Nobody says that of lunch.
  const late = what === 'lunch' || what === 'breakfast' ? where : what
  if (way && open && stops.length === 2 && late === what) {
    return { lead: way.lead, rest: `${way.rest} and ${open}${calm}.` }
  }
  if (way) {
    return {
      lead: way.lead,
      rest: `${way.rest}.${open ? ` ${opening(late)} is ${open}${calm}.` : ''}`,
    }
  }
  if (open) return { lead: `${opening(late)} is ${open}`, rest: `${calm}.` }
  const from = clockText(shownTimes(stops[0]).start)
  const till = clockText(shownTimes(stops[stops.length - 1]).end)
  return stops.length === 1
    ? { lead: 'Just the one stop', rest: `, at ${from}.` }
    : { lead: `${stops.length} stops`, rest: `, from ${from} to ${till}.` }
}
