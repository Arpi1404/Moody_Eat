// New Year's Eve on the site: the page at /nye that a story leads to, and the
// band on the home page in the last days before it. When each is up, what the
// count says and where the buttons go. Pure functions of a clock, so `npm test`
// can check them.

import { dayOnOffer } from './planLink'

/** Who the night is for: the two buttons. */
export type NewYearsEveOccasion = 'friends' | 'date'

/** The first day in December with the band on the home page. */
const BAND_FROM = 26

const theNight = (now: Date): string => `${now.getFullYear()}-12-31`

/** Whether the planner still offers the next 31 December: from the 18th until
 * nothing is left to start that evening. */
export function canPlanNewYearsEve(now: Date): boolean {
  return dayOnOffer(now, theNight(now)) !== null
}

/** Whether the home page has the band now. Anything else that wants the same
 * place on the page gives way while this is true. */
export function showsNewYearsEveBand(now: Date): boolean {
  return now.getMonth() === 11 && now.getDate() >= BAND_FROM && canPlanNewYearsEve(now)
}

/** "5 nights to go", then "Tomorrow night" and "Tonight". Only asked while the
 * night can be planned, so the days left are the days left in December. */
export function newYearsEveCount(now: Date): string {
  const nights = 31 - now.getDate()
  if (nights === 0) return 'Tonight'
  if (nights === 1) return 'Tomorrow night'
  return `${nights} nights to go`
}

/** The planner filled in for the night: dinner at eight, then one more stop. */
export function newYearsEvePath(now: Date, occasion: NewYearsEveOccasion): string {
  return `/?plan=${occasion}&day=${theNight(now)}&time=20:00&stops=2`
}
