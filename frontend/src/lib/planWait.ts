// What the planner says while a plan is being built.
//
// Each line is something the server really does, in its order: find the area
// and search it, check opening hours at the chosen time, work out the way from
// stop to stop (assemble_quest in backend/quest_generator.py). The server does
// not report how far it has got, so the lines move on by the clock and none of
// them is ever ticked off.

import type { OccasionKey } from './occasions'
import type { CardInfo } from './questCards'
import { type DayPart, timeLabel } from './startTime'

/** The plan being built, as it was asked for. */
export interface PlanInTheMaking {
  occasion: OccasionKey
  /** As typed or picked, "Banjara Hills, Hyderabad". null = the device's
   * position, with no name found for it. */
  area: string | null
  dayPart: DayPart
  /** "17:30" */
  time: string
  /** As asked for. A card has its own number of stops, two at least. */
  stops: number
  /** The card it is made for, if any. */
  card?: CardInfo
}

/** When the second and third lines take over, and when the wait is owned up
 * to as a long one. In December 2026 half of all plans took over 4.4 seconds,
 * and about one in nine over 8. */
export const WAIT_STEPS_MS = [1600, 3200, 8000] as const

const TITLES: Record<DayPart, string> = {
  morning: 'Cooking up your morning',
  afternoon: 'Cooking up your afternoon',
  evening: 'Cooking up your evening',
  night: 'Cooking up your night out',
}

export function waitTitle(plan: PlanInTheMaking): string {
  return plan.card ? `Setting up ${plan.card.title}` : TITLES[plan.dayPart]
}

/** The area as the plan's own title will have it (_quest_title in the
 * backend): the first part, unless that is long or only a number. */
function areaName(area: string): string {
  const name = area.split(',')[0].trim()
  if (!name || name.length > 28 || /^[\d\s.-]+$/.test(name)) return 'the area'
  const lowerCase = name === name.toLowerCase() && name !== name.toUpperCase()
  return lowerCase
    ? name.replace(/(^|\s)\p{L}/gu, (letter) => letter.toUpperCase())
    : name
}

/** A card looks for the place it is about before anything else. */
function searchLine(plan: PlanInTheMaking): string {
  const where = plan.area === null ? 'you' : areaName(plan.area)
  const place = plan.card?.lookingFor
  if (!place) return `Looking around ${where}`
  return `Looking for ${place} ${where === 'the area' ? 'in' : 'near'} ${where}`
}

export function waitLines(plan: PlanInTheMaking): string[] {
  return [
    searchLine(plan),
    `Checking what's open from ${timeLabel(plan.time)}`,
    plan.stops === 1 && !plan.card
      ? 'Picking the one to go for'
      : 'Working out the way between stops',
  ]
}
