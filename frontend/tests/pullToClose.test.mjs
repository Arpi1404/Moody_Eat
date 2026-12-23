// How far, or how fast, a panel has to be pulled down before it closes.

import assert from 'node:assert/strict'
import { test } from 'node:test'
import { loadSource } from './loadSource.mjs'

const { pulledShut } = await loadSource('lib/pullToClose.ts')

test('a long pull closes the panel, however slow', () => {
  assert.equal(pulledShut(90, 4000), true)
  assert.equal(pulledShut(89, 4000), false)
})

test('a short pull closes it only as a flick', () => {
  assert.equal(pulledShut(40, 60), true)
  assert.equal(pulledShut(40, 400), false)
})

test('a tap or a wobble does not, and nor does pushing up', () => {
  assert.equal(pulledShut(0, 0), false)
  assert.equal(pulledShut(12, 10), false)
  assert.equal(pulledShut(-200, 50), false)
})
