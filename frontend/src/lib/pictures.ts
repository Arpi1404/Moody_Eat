// A picture for when there is no photo of the place itself: what that sort of
// outing, or stop, looks like. Files are in public/plans/; sources and
// photographers are in public/plans/CREDITS.md.
//
// They are never the real place, so wherever one stands in for a place it
// carries an "Example photo" tag ("Example" on the small ones).

import type { Stop } from '../types/quest'

const file = (name: string): string => `/plans/${name}.webp`

/** By the named plan's key in backend/quest_ideas.py (a backend test checks
 * that none is missing). */
const IDEA_PICTURES: Record<string, string> = {
  long_table: 'table',
  slow_coffee: 'coffee',
  quiet_corner: 'books',
  quiet_drink: 'drinks',
  games: 'bowling',
  new_thing: 'arcade',
  film: 'film',
  music: 'music',
  feast: 'feast',
  breakfast: 'breakfast',
  unusual: 'dumplings',
  sweet: 'dessert',
  bites: 'bites',
  green: 'park',
  open_table: 'terrace',
  landmark: 'street',
  open_coffee: 'coffee-outside',
  rooftop: 'rooftop',
}

export function ideaPicture(idea: string | null | undefined): string | null {
  return idea && Object.hasOwn(IDEA_PICTURES, idea)
    ? file(IDEA_PICTURES[idea])
    : null
}

// What Google says a place mainly is, when that is more telling than whether
// the stop is food, drink or something to do. First match wins.
const BY_TYPE: readonly [RegExp, string][] = [
  [/movie_theater/, 'film'],
  [/bowling_alley/, 'bowling'],
  [/amusement|arcade/, 'arcade'],
  [/ice_cream|dessert|bakery|confectionery|chocolate|donut|cake/, 'dessert'],
  [/breakfast|south_indian/, 'breakfast'],
  [/book_store|library|art_gallery|museum/, 'books'],
  [/park|garden|hiking|lake|nature/, 'park'],
]

const BY_CATEGORY: Partial<Record<Stop['category'], string>> = {
  restaurant: 'table',
  cafe: 'coffee',
  bar: 'drinks',
  attraction: 'street',
}

export interface Picturable {
  category: Stop['category']
  primaryType?: string | null
}

/** The picture for a kind of stop, or null when none fits (a badminton court
 * is not an arcade). */
export function stopPicture({ category, primaryType }: Picturable): string | null {
  const type = primaryType ?? ''
  const name =
    BY_TYPE.find(([pattern]) => pattern.test(type))?.[1] ?? BY_CATEGORY[category]
  return name ? file(name) : null
}
