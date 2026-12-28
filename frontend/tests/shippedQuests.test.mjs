// The quests that come with the site (src/lib/shippedQuests.ts), which the home
// page shows until our server answers. That they are the server's own is
// checked in backend/tests/test_curated_quests.py. Run with `npm test`.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { CURATED_CITIES } = await loadSource('lib/cities.ts')
const { heroQuests } = await loadSource('lib/catalogue.ts')
const { cities } = JSON.parse(
  readFileSync(new URL('../scripts/curated-snapshot.json', import.meta.url), 'utf8'),
)

test('every city on the home page comes with quests to open on', () => {
  for (const { key } of CURATED_CITIES) {
    const quests = cities.find((city) => city.key === key)?.quests ?? []
    assert.ok(heroQuests(quests, new Date('2026-12-28T12:00:00+05:30')).length > 0, key)
  }
})
