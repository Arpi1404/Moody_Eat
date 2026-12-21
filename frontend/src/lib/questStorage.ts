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

/** Ids in a stored list, under the given field. */
function idsIn(storageKey: string, field: string): string[] {
  try {
    const list: unknown = JSON.parse(localStorage.getItem(storageKey) ?? '[]')
    return Array.isArray(list) ? list.map((item) => String(item?.[field])) : []
  } catch {
    return []
  }
}

/** Throws out the copies of quests that were only looked at. Kept: saved ones,
 * changed ones, the one under way, and those a memory in the journal opens. */
function makeRoom(): void {
  const kept = new Set([
    ...idsIn('moodyeat:saved_quests', 'id'),
    ...idsIn('moodyeat:journal', 'questId'),
  ])
  try {
    const active = JSON.parse(localStorage.getItem('moodyeat:active_quest') ?? 'null')
    if (active?.id) kept.add(String(active.id))
  } catch {
    /* nothing under way that can be read */
  }
  for (const key of Object.keys(localStorage)) {
    if (!key.startsWith('quest_')) continue
    const id = key.slice('quest_'.length)
    if (!kept.has(id) && localStorage.getItem(editedKey(id)) !== '1') {
      localStorage.removeItem(key)
    }
  }
}

/** Stores a value, making room when the browser's storage is full (the
 * journal's photos can fill it). False when it could not be stored: a full
 * disk must never stop a page from working. */
export function keepInStorage(key: string, value: string): boolean {
  try {
    localStorage.setItem(key, value)
    return true
  } catch {
    try {
      makeRoom()
      localStorage.setItem(key, value)
      return true
    } catch {
      return false
    }
  }
}

export function storeQuest(quest: Quest): boolean {
  return keepInStorage(questKey(quest.id), JSON.stringify(quest))
}

export function storeEditedQuest(quest: Quest): boolean {
  // The note first: it is what keeps the copy when room is made.
  return keepInStorage(editedKey(quest.id), '1') && storeQuest(quest)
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
