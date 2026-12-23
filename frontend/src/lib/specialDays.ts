// What a quest page says about Christmas, New Year's Eve and New Year's Day:
// the day by its name, and what is different about going out on it. Worked out
// from the day the plan is for, so a plan made before this says it too.
// Pure functions of a clock, so `npm test` can check them.

import type { Quest } from '../types/quest'
import { isoDay, questDayLabel, specialDay, toMinutes } from './startTime'

function nameOf(iso: string | null | undefined): string | null {
  const match = /^\d{4}-(\d{2})-(\d{2})$/.exec(iso ?? '')
  return match ? specialDay(Number(match[1]), Number(match[2])) : null
}

/** The day on a quest page: "Today", "Thu 3 Dec", "Tomorrow, New Year's Eve"
 * or "New Year's Eve, Thu 31 Dec". Null on quests without a day. */
export function outingDayLabel(
  iso: string | null | undefined,
  now: Date,
): string | null {
  const label = questDayLabel(iso, now)
  const name = nameOf(iso)
  if (!label || !name) return label
  return label === 'Today' || label === 'Tomorrow'
    ? `${label}, ${name}`
    : `${name}, ${label}`
}

/** Whether they are at the last stop when the day turns: it starts before
 * midnight and ends at midnight or after it. */
function lastStopSeesMidnight(stops: Quest['stops']): boolean {
  const last = stops[stops.length - 1]
  if (!last) return false
  return toMinutes(last.time_block_end) < toMinutes(last.time_block_start)
}

/** What to know before going out on one of these days, or null on any other
 * day and once the day is over. We have a place's usual weekly hours and not
 * what it does on a holiday, so it says to call. */
export function specialDayNote(
  quest: Pick<Quest, 'outing_date' | 'stops'>,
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
    return `${countdown}${name}: expect entry tickets, set menus and full tables. Call each place before you go.`
  }
  if (name === "New Year's Day") {
    return `${name}: some places open late. Call before you go.`
  }
  return `${name}: some places close early or serve a set menu. Call before you go.`
}
