// Links that open the planner already filled in:
// /?plan=friends&day=2026-12-31&time=20:00&stops=3. Anyone can type one, and a
// link in a story outlives its day, so each part is checked by itself and left
// out when it is no good: the planner then asks for that part as usual.
// Pure functions of a clock, so `npm test` can check them.

import type { OccasionKey } from './occasions'
import { DAY_PART_DEFAULT_BY_OCCASION, MIN_STOPS } from './planOptions'
import {
  DAY_PART_START,
  MAX_STOPS,
  PLAN_AHEAD_DAYS,
  type Start,
  isoDay,
  keepStartValid,
  timeChoices,
} from './startTime'

/** Every part of such a link: all of them leave the address together. */
export const PLAN_LINK_PARAMS = ['plan', 'day', 'time', 'stops'] as const

export interface PlanLink {
  occasion: OccasionKey
  /** null = no day or time worth keeping: the occasion's usual start. */
  start: Start | null
  /** null = none given: whatever the planner has. */
  stopCount: number | null
}

const isOccasion = (value: string | null): value is OccasionKey =>
  value !== null && Object.keys(DAY_PART_DEFAULT_BY_OCCASION).includes(value)

/** How many days from today a "YYYY-MM-DD" is, or null when it is not a day
 * the planner offers, today included once nothing is left to start. */
function offsetOnOffer(now: Date, iso: string | null): number | null {
  for (let offset = 0; offset <= PLAN_AHEAD_DAYS; offset += 1) {
    if (isoDay(now, offset) === iso) {
      return timeChoices(now, offset).length > 0 ? offset : null
    }
  }
  return null
}

/** What a link asks the planner to open with, or null when it is not one. */
export function readPlanLink(params: URLSearchParams, now: Date): PlanLink | null {
  const occasion = params.get('plan')
  if (!isOccasion(occasion)) return null

  const day = offsetOnOffer(now, params.get('day'))
  const asked = params.get('time')
  // A time with no day is for today.
  const time = asked !== null && timeChoices(now, day ?? 0).includes(asked) ? asked : null
  const start =
    day === null && time === null
      ? null
      : keepStartValid(now, {
          offset: day ?? 0,
          time: time ?? DAY_PART_START[DAY_PART_DEFAULT_BY_OCCASION[occasion]],
        })

  const stops = /^\d$/.test(params.get('stops') ?? '') ? Number(params.get('stops')) : 0
  return {
    occasion,
    start,
    stopCount: stops >= MIN_STOPS && stops <= MAX_STOPS ? stops : null,
  }
}

/** Where /nye leads: a friends night on the next 31 December, or the friends
 * planner as it is while that is too far ahead to plan. */
export function newYearsEvePath(now: Date): string {
  const day = `${now.getFullYear()}-12-31`
  return offsetOnOffer(now, day) === null
    ? '/?plan=friends'
    : `/?plan=friends&day=${day}&time=20:00&stops=3`
}
