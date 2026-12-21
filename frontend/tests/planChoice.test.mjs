// Choosing between plans, and what Swap asks first. Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { keepPlanChoice, keptPlanChoice, requestForMore, requestForOption } =
  await loadSource('lib/planChoice.ts')
const { moodLabel } = await loadSource('lib/moods.ts')
const { swapReasonsFor } = await loadSource('lib/swapReasons.ts')

const quest = (...ids) => ({
  stops: ids.map((id) => ({ place: { provider_id: id } })),
})
const request = {
  location: 'Madhapur',
  occasion: 'friends',
  mood: 'surprise',
  cost_estimate: 'mid',
  people: 4,
  exclude_place_ids: ['old1', 'a'],
}
const game = { mood: 'fun', idea: 'games', name: 'Game On', line: '', quest: quest('a', 'b') }
const plain = { mood: null, idea: null, name: 'A plan', line: '', quest: quest('c') }

test('a picked plan is remembered by its own mood and name', () => {
  const next = requestForOption(request, game)
  assert.equal(next.mood, 'fun')
  assert.equal(next.idea, 'games')
  assert.equal(next.location, 'Madhapur')
  assert.equal(requestForOption(request, plain).mood, 'surprise')
  assert.equal(requestForOption(request, plain).idea, undefined)
})

test('more plans steer clear of the ones just shown', () => {
  const more = requestForMore({ options: [game, plain], request }, 7)
  assert.equal(more.variety_seed, 7)
  assert.deepEqual(more.exclude_place_ids, ['a', 'b', 'c', 'old1'])
})

test('never more places than the server takes, the newest first', () => {
  const many = Array.from({ length: 40 }, (_, i) => `p${i}`)
  const more = requestForMore(
    { options: [game], request: { ...request, exclude_place_ids: many } },
    1,
  )
  assert.equal(more.exclude_place_ids.length, 30)
  assert.deepEqual(more.exclude_place_ids.slice(0, 3), ['a', 'b', 'p0'])
})

test('plans are kept for a reload, and rubbish is not', () => {
  const kept = new Map()
  globalThis.sessionStorage = {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => kept.set(key, value),
  }
  assert.equal(keptPlanChoice(), null)
  keepPlanChoice({ options: [game], request })
  assert.deepEqual(keptPlanChoice(), { options: [game], request })
  for (const bad of ['{', '[]', '{"options":[]}', '{"options":[1]}']) {
    for (const key of kept.keys()) kept.set(key, bad)
    assert.equal(keptPlanChoice(), null)
  }
  delete globalThis.sessionStorage
  assert.equal(keptPlanChoice(), null)
})

test('moods are worded for who is going', () => {
  assert.equal(moodLabel('talk', 'friends'), 'Just talk')
  assert.equal(moodLabel('talk', 'solo'), 'Slow down')
  assert.equal(moodLabel('fun', 'solo'), 'Do something fun')
})

test('only somewhere that serves something can be fancier', () => {
  const keys = (category) => swapReasonsFor(category).map((r) => r.key)
  assert.deepEqual(keys('restaurant'), ['quieter', 'livelier', 'fancier', 'different'])
  assert.deepEqual(keys('attraction'), ['quieter', 'livelier', 'different'])
})
