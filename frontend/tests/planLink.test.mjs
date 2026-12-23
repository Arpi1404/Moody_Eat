// Links that open the planner already filled in. Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { PLAN_LINK_PARAMS, newYearsEvePath, readPlanLink } = await loadSource('lib/planLink.ts')

// Wednesday 23 December 2026, 3:10 pm on the device.
const now = new Date(2026, 11, 23, 15, 10)
const read = (query, at = now) => readPlanLink(new URLSearchParams(query), at)
const start = (query, at) => read(query, at).start
const stops = (query) => read(query).stopCount

test('a whole link fills in the occasion, day, time and stops', () => {
  assert.deepEqual(read('plan=friends&day=2026-12-31&time=20:00&stops=3'), {
    occasion: 'friends',
    start: { offset: 8, time: '20:00' },
    stopCount: 3,
  })
})

test('the occasion alone opens the planner as it always did', () => {
  for (const occasion of ['date', 'friends', 'solo', 'family']) {
    assert.deepEqual(read(`plan=${occasion}`), { occasion, start: null, stopCount: null })
  }
})

test('without an occasion it is not one of these links', () => {
  for (const query of ['', 'day=2026-12-31&time=20:00', 'plan=', 'plan=party', 'plan=toString', 'plan=Friends']) {
    assert.equal(read(query), null)
  }
})

test('a day that is not on offer is ignored', () => {
  for (const day of [
    '', '2026-12-22', '2025-12-31', '2027-01-06', '2026-12-32', '2026-13-01',
    '2026-12-3', '31-12-2026', 'tomorrow', '2026-12-31T20:00',
  ]) {
    assert.equal(start(`plan=friends&day=${day}`), null, day)
    // The rest of the link still counts, for today.
    assert.deepEqual(start(`plan=friends&day=${day}&time=20:00`), { offset: 0, time: '20:00' }, day)
  }
  // The last day on offer is.
  assert.deepEqual(start('plan=friends&day=2027-01-05'), { offset: 13, time: '20:00' })
})

test('a time that is not on offer is ignored', () => {
  for (const time of ['', '06:30', '22:30', '20:15', '8pm', '20:00:00', '25:00', '9:00']) {
    assert.equal(start(`plan=friends&time=${time}`), null, time)
    // The day still counts, at the occasion's usual start.
    assert.deepEqual(start(`plan=friends&day=2026-12-31&time=${time}`), { offset: 8, time: '20:00' }, time)
  }
  // Past for today, on offer for tomorrow.
  assert.equal(start('plan=date&time=15:00'), null)
  assert.deepEqual(start('plan=date&time=15:30'), { offset: 0, time: '15:30' })
  assert.deepEqual(start('plan=date&day=2026-12-24&time=15:00'), { offset: 1, time: '15:00' })
})

test('a link for today keeps to today when its time has gone', () => {
  assert.deepEqual(start('plan=solo&day=2026-12-23'), { offset: 0, time: '15:30' })
  const lateOn31 = new Date(2026, 11, 31, 20, 40)
  assert.deepEqual(
    start('plan=friends&day=2026-12-31&time=20:00&stops=3', lateOn31),
    { offset: 0, time: '21:00' },
  )
  // Nothing is left to start today: today is not on offer.
  assert.equal(start('plan=friends&day=2026-12-31', new Date(2026, 11, 31, 22, 5)), null)
})

test('stops are one to four, or ignored', () => {
  for (const n of [1, 2, 3, 4]) assert.equal(stops(`plan=date&stops=${n}`), n)
  for (const bad of ['', '0', '5', '-1', '2.5', '03', 'three', '1e0']) {
    assert.equal(stops(`plan=date&stops=${bad}`), null, bad)
  }
})

test('every part of the link leaves the address', () => {
  assert.deepEqual([...PLAN_LINK_PARAMS], ['plan', 'day', 'time', 'stops'])
})

test("/nye is a friends night on New Year's Eve while that can be planned", () => {
  const filled = (year) => `/?plan=friends&day=${year}-12-31&time=20:00&stops=3`
  assert.equal(newYearsEvePath(now), filled(2026))
  assert.equal(newYearsEvePath(new Date(2026, 11, 18, 0, 1)), filled(2026))
  assert.equal(newYearsEvePath(new Date(2026, 11, 31, 21, 0)), filled(2026))
  // Too far ahead, over for the night, and a year away.
  assert.equal(newYearsEvePath(new Date(2026, 11, 17, 23, 59)), '/?plan=friends')
  assert.equal(newYearsEvePath(new Date(2026, 11, 31, 22, 5)), '/?plan=friends')
  assert.equal(newYearsEvePath(new Date(2027, 0, 1, 9)), '/?plan=friends')
  // And what it leads to is a link the planner reads in full.
  assert.deepEqual(read(newYearsEvePath(now).slice(2)), {
    occasion: 'friends',
    start: { offset: 8, time: '20:00' },
    stopCount: 3,
  })
})
