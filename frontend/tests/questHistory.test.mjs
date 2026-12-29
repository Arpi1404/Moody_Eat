// Which places a new plan is asked to stay away from. Run with `npm test`.

import assert from 'node:assert/strict'
import test, { beforeEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const { getRecentPlaceIds, placesToAvoid, recordQuestPlaces } =
  await loadSource('lib/questHistory.ts')

beforeEach(() => {
  const kept = new Map()
  globalThis.localStorage = {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => kept.set(key, String(value)),
  }
})

const plan = (...ids) => ({ stops: ids.map((id) => ({ place: { provider_id: id, name: id } })) })

test('the places of the plan on screen come first, then the recent ones, each once', () => {
  recordQuestPlaces(plan('old-1', 'old-2', 'here-1'))
  const avoid = placesToAvoid([plan('here-1', 'here-2')])
  assert.deepEqual(avoid.slice(0, 2), ['here-1', 'here-2'])
  assert.deepEqual([...avoid].sort(), ['here-1', 'here-2', 'old-1', 'old-2'])
})

test('never more than the server takes, and the plan on screen is never cut', () => {
  for (let i = 0; i < 12; i++) recordQuestPlaces(plan(`a${i}`, `b${i}`, `c${i}`, `d${i}`))
  const plans = [plan('x1', 'x2', 'x3'), plan('y1', 'y2')]
  const avoid = placesToAvoid(plans)
  assert.ok(avoid.length <= 30, `${avoid.length}`)
  assert.deepEqual(avoid.slice(0, 5), ['x1', 'x2', 'x3', 'y1', 'y2'])
})

test('a place without an id is left out, and nothing kept is no trouble', () => {
  assert.deepEqual(placesToAvoid([plan('', 'one')]), ['one'])
  assert.deepEqual(getRecentPlaceIds(), [])
})
