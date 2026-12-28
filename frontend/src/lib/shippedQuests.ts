// The hand-made quests as they were when the site was built. The home page
// shows these while it waits for our server, which can need several seconds
// to wake up.
//
// It is the file the guides are made from. backend/scripts/export_curated.py
// writes it, and a backend test fails when it is not what the server sends.

import type { Quest } from '../types/quest'
import type { CityKey } from './cities'

type Snapshot = { cities: { key: CityKey; quests: Quest[] }[] }

let file: Promise<Snapshot> | null = null

// Fetched on its own rather than built into the app: the headline does not
// wait for it, and other pages never ask for it.
function load(): Promise<Snapshot> {
  file ??= import('../../scripts/curated-snapshot.json').then(
    (module) => module.default as unknown as Snapshot,
  )
  return file
}

/** One city's quests, or none when the file could not be fetched. */
export async function shippedQuests(city: CityKey): Promise<Quest[]> {
  try {
    return (await load()).cities.find((c) => c.key === city)?.quests ?? []
  } catch {
    return []
  }
}

// A visit that starts on the home page needs it as soon as the page is drawn.
if (window.location.pathname === '/') load().catch(() => undefined)
