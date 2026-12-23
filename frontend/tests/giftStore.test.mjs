// What a tab remembers about presents. Run with `npm test`.

import assert from 'node:assert/strict'
import test, { beforeEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const { readDraft, saveDraft } = await loadSource('lib/giftStore.ts')

let kept
beforeEach(() => {
  kept = new Map()
  globalThis.window = {
    sessionStorage: {
      getItem: (key) => kept.get(key) ?? null,
      setItem: (key, value) => kept.set(key, value),
      removeItem: (key) => kept.delete(key),
    },
  }
})

const typed = { to: 'Priya', from: 'Rohan', note: 'Wear the good shoes.', paper: 'midnight', surprise: true }

test('what was typed for a plan is there again, and only for that plan', () => {
  assert.equal(readDraft('q1'), null)
  saveDraft('q1', typed)
  assert.deepEqual(readDraft('q1'), typed)
  assert.equal(readDraft('q2'), null)
})

test('a draft nobody could have typed is made safe or left out', () => {
  saveDraft('q1', { ...typed, note: 'see www.evil.com', paper: 'gold' })
  assert.equal(readDraft('q1').note, 'see (link removed)')
  assert.equal(readDraft('q1').paper, 'kraft')
  kept.set('moodyeat:gift_draft:q1', '{broken')
  assert.equal(readDraft('q1'), null)
})

test('with no storage nothing is kept and nothing breaks', () => {
  globalThis.window = {
    get sessionStorage() {
      throw new Error('blocked')
    },
  }
  saveDraft('q1', typed)
  assert.equal(readDraft('q1'), null)
})
