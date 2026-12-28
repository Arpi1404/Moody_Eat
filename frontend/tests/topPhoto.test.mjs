// The top photo of the home page loads before the other pictures. Run with
// `npm test`.

import assert from 'node:assert/strict'
import test, { beforeEach, mock } from 'node:test'
import { loadSource } from './loadSource.mjs'

const { isTopPhotoDone, onTopPhotoDone, resetTopPhoto, topPhotoDone } =
  await loadSource('lib/topPhoto.ts')

const listeners = new Map()
let told = 0
const tell = () => {
  told += 1
}

beforeEach(() => {
  mock.timers.reset()
  mock.timers.enable({ apis: ['setTimeout'] })
  globalThis.window = {
    setTimeout: (...args) => setTimeout(...args),
    addEventListener: (name, run) => listeners.set(name, run),
  }
  listeners.clear()
  told = 0
  resetTopPhoto()
})

test('the others wait for the top photo, and are told once', () => {
  onTopPhotoDone(tell)
  onTopPhotoDone(() => tell())
  assert.equal(isTopPhotoDone(), false)
  topPhotoDone()
  topPhotoDone()
  assert.equal(isTopPhotoDone(), true)
  assert.equal(told, 2)
})

test('they do not wait for a photo that never comes', () => {
  onTopPhotoDone(tell)
  mock.timers.tick(2400)
  assert.equal(told, 0)
  mock.timers.tick(200)
  assert.equal(told, 1)
})

test('a visitor who scrolls down gets them at once', () => {
  onTopPhotoDone(tell)
  listeners.get('scroll')()
  assert.equal(told, 1)
})

test('one that is gone from the page is not told', () => {
  onTopPhotoDone(tell)()
  topPhotoDone()
  assert.equal(told, 0)
})
