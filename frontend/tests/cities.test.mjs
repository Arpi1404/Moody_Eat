// Which city's hand-made quests a visitor sees first. Run with `npm test`.

import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { cityToShowFirst, isElsewhere, nearestCity } = await loadSource('lib/cities.ts')

const HAUZ_KHAS = { lat: 28.55, lng: 77.2 }
const NOIDA = { lat: 28.57, lng: 77.32 }
const JAIPUR = { lat: 26.91, lng: 75.79 }
const CHENNAI = { lat: 13.08, lng: 80.27 }
const MUMBAI = { lat: 19.08, lng: 72.88 }
const BRATISLAVA = { lat: 48.15, lng: 17.11 }

test('Delhi and Noida are in the Gurgaon area', () => {
  assert.equal(nearestCity(HAUZ_KHAS), 'gurgaon')
  assert.equal(nearestCity(NOIDA), 'gurgaon')
  assert.equal(cityToShowFirst(HAUZ_KHAS), 'gurgaon')
})

test('another Indian city opens on the closest one, without calling it near', () => {
  assert.equal(nearestCity(JAIPUR), null)
  assert.equal(cityToShowFirst(JAIPUR), 'gurgaon')
  assert.equal(cityToShowFirst(CHENNAI), 'bangalore')
  assert.equal(cityToShowFirst(MUMBAI), 'hyderabad')
})

test('abroad there is no closest city: the page uses its default', () => {
  assert.equal(cityToShowFirst(BRATISLAVA), null)
})

test('the city shown is an example to anyone who is not in it', () => {
  assert.equal(isElsewhere(HAUZ_KHAS, null), false)
  assert.equal(isElsewhere(MUMBAI, null), true)
  assert.equal(isElsewhere(BRATISLAVA, null), true)
  // Looking at another city's quests does not put the visitor in it.
  assert.equal(isElsewhere(MUMBAI, 'bangalore'), true)
})

test('when we cannot tell where they are, only a chosen city counts as theirs', () => {
  assert.equal(isElsewhere(null, null), true)
  assert.equal(isElsewhere(null, 'hyderabad'), false)
})
