// Broken links, full storage and pictures. Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { decodeQuestFromUrl, encodeQuestForUrl } = await loadSource('lib/questShare.ts')
const { keepInStorage, storeEditedQuest, storeQuest } = await loadSource('lib/questStorage.ts')
const { ideaPicture, stopPicture } = await loadSource('lib/pictures.ts')

const stop = {
  place: { name: 'Chutneys', lat: 17.4, lng: 78.4, provider_id: 'p1' },
  category: 'restaurant',
  time_block_start: '19:00:00',
  time_block_end: '20:00:00',
}
const quest = { id: 'q1', title: 'Out', total_duration_minutes: 60, occasion: 'date', stops: [stop] }

test('a shared quest survives its link', async () => {
  assert.deepEqual(await decodeQuestFromUrl(await encodeQuestForUrl(quest)), quest)
})

test('a damaged link is no quest, not a broken page', async () => {
  const bad = [
    null, [], 'x', {}, { ...quest, stops: [] }, { ...quest, stops: [{}] },
    { ...quest, stops: [null] }, { ...quest, title: 5 },
    { ...quest, total_duration_minutes: null },
    { ...quest, stops: [{ ...stop, time_block_start: undefined }] },
    { ...quest, stops: [{ ...stop, place: { name: 'X' } }] },
  ]
  for (const value of bad) {
    assert.equal(await decodeQuestFromUrl(await encodeQuestForUrl(value)), null)
  }
  const whole = await encodeQuestForUrl(quest)
  assert.equal(await decodeQuestFromUrl(whole.slice(0, whole.length / 2)), null)
})

/** A browser storage that holds so many characters. */
function storageOf(limit) {
  const store = {}
  const hidden = (name, value) => Object.defineProperty(store, name, { value })
  hidden('getItem', (key) => (Object.hasOwn(store, key) ? store[key] : null))
  hidden('removeItem', (key) => { delete store[key] })
  hidden('setItem', (key, value) => {
    const others = Object.keys(store).filter((k) => k !== key)
    const size = others.reduce((sum, k) => sum + store[k].length, 0)
    if (size + value.length > limit) throw new Error('QuotaExceededError')
    store[key] = value
  })
  return store
}

test('full storage lets go of quests only looked at, never kept ones', () => {
  const store = (globalThis.localStorage = storageOf(1500))
  store.setItem('moodyeat:saved_quests', JSON.stringify([{ id: 'saved' }]))
  store.setItem('moodyeat:journal', JSON.stringify([{ questId: 'remembered' }]))
  for (const id of ['saved', 'remembered', 'seen1', 'seen2']) storeQuest({ ...quest, id })
  storeEditedQuest({ ...quest, id: 'changed' })
  assert.equal(keepInStorage('photo', 'x'.repeat(500)), true)
  assert.deepEqual(
    Object.keys(store).filter((k) => k.startsWith('quest_')).sort(),
    ['quest_changed', 'quest_remembered', 'quest_saved'],
  )
  assert.equal(keepInStorage('huge', 'x'.repeat(5000)), false)
  assert.ok(store.getItem('quest_saved'))
  delete globalThis.localStorage
  assert.equal(storeQuest(quest), false)
})

test('an example picture fits the place, or there is none', () => {
  assert.equal(ideaPicture('games'), '/plans/bowling.webp')
  assert.equal(ideaPicture('constructor'), null)
  assert.equal(ideaPicture(null), null)
  const of = (category, primaryType) => stopPicture({ category, primaryType })
  assert.equal(of('activity', 'movie_theater'), '/plans/film.webp')
  assert.equal(of('activity', 'sports_complex'), null)
  assert.equal(of('activity', 'amusement_park'), '/plans/arcade.webp')
  assert.equal(of('restaurant', 'indian_restaurant'), '/plans/table.webp')
  assert.equal(of('attraction', null), '/plans/street.webp')
})
