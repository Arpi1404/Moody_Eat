// Which stops may show Google's stars. Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { shownRating } = await loadSource('lib/shownRating.ts')

const stop = (distance_meters, rating = 4.5) => ({ place: { distance_meters, rating } })

test('an old copy of a ready-made plan shows no kept rating', () => {
  assert.equal(shownRating({ origin: 'curated' }, stop(0)), null)
})

test('a place swapped into a ready-made plan shows its live rating', () => {
  assert.equal(shownRating({ origin: 'curated' }, stop(420)), 4.5)
})

test('plans people build themselves are left as they were', () => {
  assert.equal(shownRating({ origin: 'custom' }, stop(0)), 4.5)
  assert.equal(shownRating({}, stop(0)), 4.5)
})

test('a stop with no rating shows none', () => {
  assert.equal(shownRating({ origin: 'curated' }, stop(420, null)), null)
})
