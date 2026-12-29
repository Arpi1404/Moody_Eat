// What the home page remembers while a visitor is away on a quest, so that
// coming back puts them where they were. Kept in memory only: it matters for
// this visit and nothing else, and a reload should start fresh.

import type { Quest } from '../types/quest'

export type HomeView = {
  city: string
  scrollY: number
  rowScrollLeft: number
  deckScrollLeft?: number
}

let savedView: HomeView | null = null

/** Called as the visitor leaves the home page for a quest. */
export function saveHomeView(view: HomeView): void {
  savedView = view
}

/** The saved view, once. A second call gets nothing, so an old view can never
 * be restored on a later, unrelated visit to the page. */
export function takeHomeView(): HomeView | null {
  const view = savedView
  savedView = null
  return view
}

/** The city quest lists, kept here rather than in the page so they outlive it:
 * coming back draws the row at once, with no loading state and no request. */
export const CITY_LIST_MAX_AGE_MS = 30 * 60 * 1000

const cityLists = new Map<string, { quests: Quest[]; at: number }>()

export function cacheCityQuests(
  city: string,
  quests: Quest[],
  now: number = Date.now(),
): void {
  cityLists.set(city, { quests, at: now })
}

/** The list for a city, or null when none is kept or it is too old. */
export function cachedCityQuests(
  city: string,
  now: number = Date.now(),
): Quest[] | null {
  const entry = cityLists.get(city)
  if (!entry) return null
  if (now - entry.at > CITY_LIST_MAX_AGE_MS) {
    cityLists.delete(city)
    return null
  }
  return entry.quests
}

/** For tests: forget everything. */
export function resetHomeReturn(): void {
  savedView = null
  cityLists.clear()
}
