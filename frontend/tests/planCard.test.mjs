// When a plan that comes back from the card's buttons is worth opening.
// Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { costsLess } = await loadSource('lib/budget.ts')
const { samePlaces } = await loadSource('lib/questStorage.ts')

const stop = (id, price = {}) => ({ place: { provider_id: id, name: id, ...price } })
const quest = (min, max, ...stops) => ({
  est_total_per_person_min_inr: min,
  est_total_per_person_max_inr: max,
  stops,
})

test('cheaper goes by the middle of the price on the page', () => {
  const now = quest(800, 1600, stop('a'))
  assert.equal(costsLess(quest(400, 800, stop('b')), now), true)
  // Starts lower, but is dearer in the end.
  assert.equal(costsLess(quest(700, 2400, stop('b')), now), false)
  assert.equal(costsLess(quest(800, 1600, stop('b')), now), false)
})

test('without a price on both there is no telling', () => {
  assert.equal(costsLess(quest(null, null, stop('b')), quest(800, 1600, stop('a'))), null)
  assert.equal(costsLess(quest(400, 800, stop('b')), quest(null, null, stop('a'))), null)
})

test('the same places in the same order are no new plan', () => {
  const now = quest(800, 1600, stop('a'), stop('b'))
  assert.equal(samePlaces(quest(400, 800, stop('a'), stop('b')), now), true)
  assert.equal(samePlaces(quest(800, 1600, stop('b'), stop('a')), now), false)
  assert.equal(samePlaces(quest(800, 1600, stop('a')), now), false)
  assert.equal(samePlaces(quest(800, 1600, stop('a'), stop('c')), now), false)
})
