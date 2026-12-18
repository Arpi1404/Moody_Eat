// The home page's memory of where a visitor left, and its city lists. Run
// with `npm test`.

import assert from 'node:assert/strict'
import test, { beforeEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  CITY_LIST_MAX_AGE_MS,
  cacheCityQuests,
  cachedCityQuests,
  resetHomeReturn,
  saveHomeView,
  takeHomeView,
} = await loadSource('lib/homeReturn.ts')
const { backMode, backTarget, startsAtTop } = await loadSource('lib/backMode.ts')

beforeEach(() => resetHomeReturn())

test('a saved view is given back once', () => {
  const view = { city: 'a', scrollY: 1080, rowScrollLeft: 300 }
  saveHomeView(view)
  assert.deepEqual(takeHomeView(), view)
  assert.equal(takeHomeView(), null)
})

test('nothing saved gives nothing', () => {
  assert.equal(takeHomeView(), null)
})

test('the latest save wins', () => {
  saveHomeView({ city: 'a', scrollY: 1, rowScrollLeft: 0 })
  saveHomeView({ city: 'b', scrollY: 2, rowScrollLeft: 5 })
  assert.equal(takeHomeView().city, 'b')
})

test('a city list is kept for 30 minutes, then dropped', () => {
  const quests = [{ id: 'q1' }]
  cacheCityQuests('a', quests, 1000)
  assert.equal(cachedCityQuests('a', 1000 + CITY_LIST_MAX_AGE_MS), quests)
  assert.equal(cachedCityQuests('a', 1000 + CITY_LIST_MAX_AGE_MS + 1), null)
  // Once dropped it stays gone, even if asked with an earlier clock.
  assert.equal(cachedCityQuests('a', 1000), null)
})

test('lists are kept per city', () => {
  cacheCityQuests('a', [{ id: 'x' }], 0)
  assert.equal(cachedCityQuests('b', 0), null)
})

test('back steps through history only for a direct open with an earlier entry', () => {
  assert.equal(backMode({ direct: true, historyIndex: 1 }), 'history')
  assert.equal(backMode({ direct: true, historyIndex: 0 }), 'link')
  assert.equal(backMode({ direct: true, historyIndex: undefined }), 'link')
  assert.equal(backMode({ direct: false, historyIndex: 3 }), 'link')
  assert.equal(backMode({ direct: undefined, historyIndex: 3 }), 'link')
})

test('the back target is a fixed word', () => {
  assert.equal(backTarget('/'), 'home')
  assert.equal(backTarget('/saved'), 'saved')
  assert.equal(backTarget('/journal'), 'journal')
  assert.equal(backTarget('/by/someone'), 'quests')
  assert.equal(backTarget('/elsewhere'), 'other')
})

test('a new page starts at the top, a quest redrawn in place does not', () => {
  assert.equal(startsAtTop('/', '/quest/preview/abc'), true)
  assert.equal(startsAtTop('/quest/a', '/quest/b'), false)
  assert.equal(startsAtTop('/q/abc', '/quest/b'), false)
  assert.equal(startsAtTop('/quest/a', '/'), true)
})
