// What the planner asks besides where: the occasion, when, the budget and how
// many stops. Shared by the home sheet and "Change plan" on a quest page, so
// the same choices always make the same request.
// Pure functions of a clock, so `npm test` can check them.

import type { QuestGenerationRequest } from '../types/quest'
import type { OccasionKey } from './occasions'
import {
  DAY_PART_START,
  LATEST_START_MIN,
  MAX_STOPS,
  PLAN_AHEAD_DAYS,
  START_STEP_MIN,
  type DayPart,
  type Start,
  isoDay,
  keepStartValid,
  maxStopsFor,
  spokenDayPart,
  startForDayPart,
  toHhmm,
  toMinutes,
} from './startTime'

export const BUDGET_OPTIONS = [
  { value: 'cheap', label: 'Cheap' },
  { value: 'mid', label: 'Mid' },
  { value: 'splurge', label: 'Splurge' },
] as const

export type Budget = (typeof BUDGET_OPTIONS)[number]['value']

// Stops are the honest size question ("how big an evening?"); duration is an
// output of the plan, not an input. 1 = "just pick me one good place".
export const MIN_STOPS = 1
/** What the planner starts at, and what the server plans when none is sent. */
export const DEFAULT_STOPS = 2

// One tap for the usual start of each part of the day; the day and time
// pickers under them set anything else.
export const DAY_PART_OPTIONS = [
  { value: 'morning', label: 'Morning' },
  { value: 'afternoon', label: 'Afternoon' },
  { value: 'evening', label: 'Evening' },
  { value: 'night', label: 'Night' },
] as const satisfies readonly { value: DayPart; label: string }[]

// Mirrors the backend's per-occasion default start times, so the preselected
// pill matches what the engine would do anyway.
export const DAY_PART_DEFAULT_BY_OCCASION: Record<OccasionKey, DayPart> = {
  date: 'evening',
  friends: 'night',
  solo: 'morning',
  family: 'afternoon',
}

// Solo trips always count as 1 person; family trips as 4
export const PEOPLE_BY_OCCASION: Record<OccasionKey, number> = {
  date: 2,
  friends: 4,
  solo: 1,
  family: 4,
}

export interface PlanChoice {
  occasion: OccasionKey
  budget: Budget
  stopCount: number
  /** null = the occasion's usual start, today (or tomorrow once it is past). */
  start: Start | null
}

/** The planner's part of a generate request; the caller adds where. */
export type PlanFields = Required<
  Pick<
    QuestGenerationRequest,
    | 'occasion'
    | 'cost_estimate'
    | 'people'
    | 'stop_count'
    | 'day_part'
    | 'start_date'
    | 'start_time'
  >
>

export interface ResolvedPlan {
  /** The start as it will be sent: moved on if the chosen one has passed. */
  start: Start
  dayPart: DayPart
  /** The stops as they will be sent: no more than this plan can hold. */
  stops: number
  fields: PlanFields
}

const isNewYearsEve = (now: Date, offset: number): boolean =>
  isoDay(now, offset).endsWith('-12-31')

/** The occasion's usual start on a day, moved on once that is over. A date on
 * New Year's Eve starts at eight and not at half past five: an evening that is
 * over by nine misses midnight. */
export function usualStart(now: Date, occasion: OccasionKey, offset: number): Start {
  if (occasion === 'date' && isNewYearsEve(now, offset)) {
    const night = startForDayPart(now, offset, 'night')
    if (night.offset === offset) return night
  }
  const usual = startForDayPart(now, offset, DAY_PART_DEFAULT_BY_OCCASION[occasion])
  // Over for that day, so it is the next day's: on the 30th that is eight too.
  return usual.offset === offset ? usual : usualStart(now, occasion, usual.offset)
}

/** The start on show for a choice: as chosen, or the occasion's usual one, and
 * either way one that can still be had. */
export function startOnShow(
  now: Date,
  occasion: OccasionKey,
  start: Start | null,
): Start {
  return keepStartValid(now, start ?? usualStart(now, occasion, 0))
}

/** The start when another day is picked: the same time on that day. Only a
 * date's usual time, which nobody chose, changes to New Year's Eve's and back. */
export function startOnDay(
  now: Date,
  occasion: OccasionKey,
  start: Start,
  offset: number,
): Start {
  const changes =
    occasion === 'date' &&
    isNewYearsEve(now, offset) !== isNewYearsEve(now, start.offset) &&
    start.time === usualStart(now, occasion, start.offset).time
  const time = changes ? usualStart(now, occasion, offset).time : start.time
  return keepStartValid(now, { offset, time })
}

/** What a choice becomes when it is sent, read from the clock at that moment.
 * The server checks again at the place's own clock. */
export function resolvePlan(now: Date, choice: PlanChoice): ResolvedPlan {
  const start = startOnShow(now, choice.occasion, choice.start)
  const dayPart = spokenDayPart(start.time)
  const stops = Math.max(
    MIN_STOPS,
    Math.min(choice.stopCount, maxStopsFor(choice.occasion, start.time)),
  )
  return {
    start,
    dayPart,
    stops,
    fields: {
      occasion: choice.occasion,
      cost_estimate: choice.budget,
      people: PEOPLE_BY_OCCASION[choice.occasion],
      stop_count: stops,
      day_part: dayPart,
      // The day in this device's calendar and the start time there.
      start_date: isoDay(now, start.offset),
      start_time: start.time,
    },
  }
}

const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/

/** How many days from today a "YYYY-MM-DD" is, kept to the days on offer. A
 * day already gone, or anything unreadable, is today. */
function dayOffset(now: Date, iso: string | undefined): number {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso ?? '')
  if (!match) return 0
  const day = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const offset = Math.round((day.getTime() - today.getTime()) / 86_400_000)
  if (!Number.isFinite(offset)) return 0
  return Math.max(0, Math.min(PLAN_AHEAD_DAYS, offset))
}

/** The choices a request was made from, for a sheet that starts where the
 * last plan left off. The start is one that can still be had. */
export function choiceFromRequest(
  now: Date,
  request: QuestGenerationRequest,
): PlanChoice & { start: Start } {
  const occasion = request.occasion
  const time =
    request.start_time && HHMM.test(request.start_time)
      ? request.start_time
      : DAY_PART_START[request.day_part ?? DAY_PART_DEFAULT_BY_OCCASION[occasion]]
  const wanted = request.stop_count ?? DEFAULT_STOPS
  return {
    occasion,
    budget: request.cost_estimate,
    stopCount: Math.max(MIN_STOPS, Math.min(MAX_STOPS, Math.round(wanted))),
    start: keepStartValid(now, {
      offset: dayOffset(now, request.start_date),
      time,
    }),
  }
}

/** The parts of a plan a person can change after the fact. */
export type PlanChange = 'occasion' | 'when' | 'budget' | 'stops'

/** Which parts of `next` differ from the request the quest on screen came
 * from. Empty when asking again would draw the same plan. */
export function changedFields(
  request: QuestGenerationRequest,
  next: PlanFields,
): PlanChange[] {
  const changed: PlanChange[] = []
  if (next.occasion !== request.occasion) changed.push('occasion')
  if (
    next.start_time !== request.start_time ||
    next.start_date !== request.start_date
  ) {
    changed.push('when')
  }
  if (next.cost_estimate !== request.cost_estimate) changed.push('budget')
  if (next.stop_count !== (request.stop_count ?? DEFAULT_STOPS)) {
    changed.push('stops')
  }
  return changed
}

const ONE_CHEAPER: Partial<Record<Budget, Budget>> = { splurge: 'mid', mid: 'cheap' }

/** "Cheaper", in one tap: the same plan a budget lower, or null when it is the
 * cheapest already. Counted from what the plan came out as: asked for a splurge
 * where there is none, the planner makes it a mid one. */
export function cheaperFields(
  now: Date,
  request: QuestGenerationRequest,
  cameOutAs: Budget,
): PlanFields | null {
  const budget = ONE_CHEAPER[cameOutAs]
  if (!budget) return null
  return resolvePlan(now, { ...choiceFromRequest(now, request), budget }).fields
}

/** "Later start", in one tap: the same plan an hour after the first stop of
 * this one, or null when that is past the last start of the day. */
export function laterFields(
  now: Date,
  request: QuestGenerationRequest,
  firstStart: string,
): PlanFields | null {
  const wanted =
    Math.ceil((toMinutes(firstStart) + 60) / START_STEP_MIN) * START_STEP_MIN
  if (!(wanted <= LATEST_START_MIN)) return null
  const choice = choiceFromRequest(now, request)
  const { fields } = resolvePlan(now, {
    ...choice,
    start: { offset: choice.start.offset, time: toHhmm(wanted) },
  })
  // With today over, the next start is tomorrow's. That is another day out.
  return fields.start_date === (request.start_date ?? isoDay(now, 0)) &&
    toMinutes(fields.start_time) >= wanted
    ? fields
    : null
}

/** The note for a plan that came back with fewer stops than were asked for.
 * Nothing when it has them all, and nothing when it has none: an empty plan
 * says so itself. */
export function shortfallMessage(
  found: number,
  wanted: number,
  startTime: string,
): string | undefined {
  if (found <= 0 || found >= wanted) return undefined
  const plural = found === 1 ? '' : 's'
  return Number(startTime.slice(0, 2)) >= 21
    ? `It's late, so fewer places are open: found ${found} stop${plural}.`
    : `Found ${found} great stop${plural} — couldn't fill all ${wanted} at this time and place.`
}
