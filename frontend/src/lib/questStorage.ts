// The copy of a quest this browser keeps under `quest_<id>`, and a note of
// whether its stops were changed here.
//
// The note matters because a quest can arrive from somewhere that still holds
// the plan as it was before the change: the page's history entry (which a
// reload keeps), or the short link it was opened from.

import type { Quest } from '../types/quest'

const questKey = (id: string): string => `quest_${id}`
const editedKey = (id: string): string => `moodyeat:edited_${id}`

/** Whether two copies of a quest plan the same outing: the same places in the
 * same order, at the same times. */
export function samePlan(a: Quest, b: Quest): boolean {
  const plan = (quest: Quest): string =>
    JSON.stringify(
      quest.stops.map((stop) => [
        stop.place.provider_id,
        stop.place.name,
        stop.time_block_start.slice(0, 5),
        stop.time_block_end.slice(0, 5),
        stop.travel_to_next_minutes,
        stop.travel_mode,
      ]),
    )
  return plan(a) === plan(b)
}

/** Keep a quest that came by link. Not when this browser has the same plan
 * already: a group vote sends a plan out under another name when two in it are
 * called the same, and without a day that has gone by. */
export function storeSharedQuest(quest: Quest): void {
  try {
    const kept = JSON.parse(localStorage.getItem(questKey(quest.id)) ?? 'null') as Quest | null
    if (kept && samePlan(kept, quest)) return
  } catch {
    // A copy that cannot be read is no loss.
  }
  localStorage.setItem(questKey(quest.id), JSON.stringify(quest))
}

/** Whether two quests go to the same places in the same order, whatever the
 * times: a new plan like that is no new plan. */
export function samePlaces(a: Quest, b: Quest): boolean {
  const places = (quest: Quest): string =>
    JSON.stringify(quest.stops.map(({ place }) => place.provider_id || place.name))
  return places(a) === places(b)
}

export function storeEditedQuest(quest: Quest): void {
  localStorage.setItem(questKey(quest.id), JSON.stringify(quest))
  localStorage.setItem(editedKey(quest.id), '1')
}

/** This browser's changed copy of a quest, or null if it never changed it. */
export function readEditedQuest(id: string): Quest | null {
  try {
    if (localStorage.getItem(editedKey(id)) !== '1') return null
    const raw = localStorage.getItem(questKey(id))
    return raw ? (JSON.parse(raw) as Quest) : null
  } catch {
    return null
  }
}
