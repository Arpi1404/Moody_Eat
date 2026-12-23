// What a quest page says about going out at Christmas, on New Year's Eve and on
// New Year's Day. Worked out from the day the plan is for, so a plan made
// before this says it too.
// Pure functions of a clock, so `npm test` can check them.

import type { Quest } from '../types/quest'
import { isoDay, specialDay, toMinutes } from './startTime'

function nameOf(iso: string | null | undefined): string | null {
  const match = /^\d{4}-(\d{2})-(\d{2})$/.exec(iso ?? '')
  return match ? specialDay(Number(match[1]), Number(match[2])) : null
}

/** Whether they are at the last stop when the day turns: it starts before
 * midnight and ends at midnight or after it. */
function lastStopSeesMidnight(stops: Quest['stops']): boolean {
  const last = stops[stops.length - 1]
  if (!last) return false
  return toMinutes(last.time_block_end) < toMinutes(last.time_block_start)
}

/** A night out for two or for friends that is over too soon: nowhere near is
 * listed as open at midnight, or the plan starts too early to last. */
function stopsShortOfMidnight({ occasion, stops }: Pick<Quest, 'occasion' | 'stops'>): boolean {
  const last = stops[stops.length - 1]
  return (
    (occasion === 'date' || occasion === 'friends') &&
    last !== undefined &&
    toMinutes(last.time_block_start) >= 18 * 60 &&
    !lastStopSeesMidnight(stops)
  )
}

/** What to know before going out on one of these days, or null on any other
 * day and once the day is over. We have a place's usual weekly hours and not
 * what it does on a holiday, so it says to call. */
export function specialDayNote(
  quest: Pick<Quest, 'occasion' | 'outing_date' | 'stops'>,
  now: Date,
): string | null {
  const iso = quest.outing_date
  const name = nameOf(iso)
  // "YYYY-MM-DD" sorts as it reads.
  if (!iso || !name || iso < isoDay(now, 0)) return null
  if (name === "New Year's Eve") {
    const countdown = lastStopSeesMidnight(quest.stops)
      ? "Your last stop runs until midnight or later, so you're there for the countdown. "
      : ''
    const tooSoon = stopsShortOfMidnight(quest)
      ? ', and ask how late they stay open: this plan ends before midnight'
      : ''
    return `${countdown}${name}: expect entry tickets, set menus and full tables. Call each place before you go${tooSoon}.`
  }
  if (name === "New Year's Day") {
    return `${name}: some places open late. Call before you go.`
  }
  return `${name}: some places close early or serve a set menu. Call before you go.`
}
