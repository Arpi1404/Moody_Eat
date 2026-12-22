// Saved keeps up with a plan redrawn on its page. Run with `npm test`.

import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { replaceInList } = await loadSource('lib/savedList.ts')

const saved = [
  { id: 'a', title: 'Other', saved_at: '2026-12-01' },
  { id: 'evening', title: 'An Evening Date', saved_at: '2026-12-10' },
  { id: 'c', title: 'Third', saved_at: '2026-12-12' },
]

test('a redrawn plan takes the old one’s place and saved date', () => {
  const swapped = replaceInList(saved, 'evening', { id: 'saturday', title: 'A Saturday Afternoon' })
  assert.deepEqual(
    swapped.next.map((q) => [q.id, q.saved_at]),
    [['a', '2026-12-01'], ['saturday', '2026-12-10'], ['c', '2026-12-12']],
  )
  assert.equal(swapped.next[1].title, 'A Saturday Afternoon')
  // What Undo puts back.
  assert.equal(swapped.previous.id, 'evening')
})

test('undo puts the old plan back where it was', () => {
  const swapped = replaceInList(saved, 'evening', { id: 'saturday', title: 'A Saturday Afternoon' })
  const undone = replaceInList(swapped.next, 'saturday', swapped.previous)
  assert.deepEqual(undone.next, saved)
})

test('a plan that was not saved is left out of Saved', () => {
  assert.equal(replaceInList(saved, 'never-saved', { id: 'new', title: 'New' }), null)
})

test('the new plan is never listed twice', () => {
  const swapped = replaceInList(saved, 'evening', { id: 'c', title: 'Third, redrawn' })
  assert.deepEqual(swapped.next.map((q) => q.id), ['a', 'c'])
})

test('the list passed in is not changed', () => {
  const before = JSON.stringify(saved)
  replaceInList(saved, 'evening', { id: 'saturday', title: 'x' })
  assert.equal(JSON.stringify(saved), before)
})
