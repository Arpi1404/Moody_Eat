// Knowing when a photo is still missing from the story card. Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { isEmptyBox } = await loadSource('lib/emptyBox.ts')
const pixels = (greens) => Uint8ClampedArray.from(greens.flatMap((green) => [40, green, 40, 255]))

test('a box without its photo is one flat colour, give or take the card’s grain', () => {
  assert.equal(isEmptyBox(pixels([30, 31, 33, 32, 30])), true)
  assert.equal(isEmptyBox(pixels([30])), true)
})

test('a photo is not flat, even a dark one', () => {
  assert.equal(isEmptyBox(pixels([22, 90, 221, 140])), false)
  assert.equal(isEmptyBox(pixels([4, 9, 14, 41])), false)
})
