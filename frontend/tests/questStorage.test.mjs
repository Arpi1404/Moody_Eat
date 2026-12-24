// The copies of quests a browser keeps. Run with `npm test`.

import assert from 'node:assert/strict'
import test, { beforeEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const { readEditedQuest, storeEditedQuest, storeSharedQuest } =
  await loadSource('lib/questStorage.ts')

let kept
beforeEach(() => {
  kept = new Map()
  globalThis.localStorage = {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => kept.set(key, String(value)),
  }
})

const stop = (name, start, end) => ({
  place: { provider_id: `id-${name}`, name },
  time_block_start: start,
  time_block_end: end,
  travel_to_next_minutes: null,
  travel_mode: null,
})
const PLAN = {
  id: 'plan-1',
  title: 'A Night Out with Friends',
  outing_date: '2026-12-25',
  stops: [stop('Copper Lanes', '18:30', '20:00'), stop('Saffron Kitchen', '20:10', '21:40')],
}
const stored = () => JSON.parse(kept.get('quest_plan-1'))

test('a quest that comes by link is kept, and a newer version of it too', () => {
  storeSharedQuest(PLAN)
  assert.deepEqual(stored(), PLAN)
  const shorter = { ...PLAN, stops: PLAN.stops.slice(0, 1) }
  storeSharedQuest(shorter)
  assert.deepEqual(stored(), shorter)
})

test('a plan that comes back from a vote does not lose its own name and day', () => {
  storeSharedQuest(PLAN)
  storeSharedQuest({ ...PLAN, title: 'Bowling, then dinner', outing_date: undefined })
  assert.deepEqual(stored(), PLAN)
})

test('a copy that cannot be read is replaced', () => {
  for (const broken of ['{"id":"plan-1"', '{"id":"plan-1"}', 'null', '"text"']) {
    kept.set('quest_plan-1', broken)
    storeSharedQuest(PLAN)
    assert.deepEqual(stored(), PLAN)
  }
})

test('a quest from a link does not count as changed here', () => {
  storeSharedQuest(PLAN)
  assert.equal(readEditedQuest('plan-1'), null)
  storeEditedQuest({ ...PLAN, title: 'Mine' })
  assert.equal(readEditedQuest('plan-1').title, 'Mine')
})
