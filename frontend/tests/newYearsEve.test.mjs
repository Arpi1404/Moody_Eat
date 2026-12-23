// New Year's Eve: how long its page and the home page's band are up, what the
// count says, and where the buttons lead. Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { canPlanNewYearsEve, newYearsEveCount, newYearsEvePath, showsNewYearsEveBand } =
  await loadSource('lib/newYearsEve.ts')
const { readPlanLink } = await loadSource('lib/planLink.ts')

/** A moment in December 2026, on the device's own clock. */
const december = (day, hour = 12, minute = 0) => new Date(2026, 11, day, hour, minute)
const newYearsDay = new Date(2027, 0, 1, 0, 1)

test('the 31st can be planned from the 18th until nothing is left to start', () => {
  assert.equal(canPlanNewYearsEve(december(17, 23, 59)), false)
  assert.equal(canPlanNewYearsEve(december(18, 0, 0)), true)
  assert.equal(canPlanNewYearsEve(december(23)), true)
  assert.equal(canPlanNewYearsEve(december(31, 21, 0)), true)
  assert.equal(canPlanNewYearsEve(december(31, 22, 5)), false)
  assert.equal(canPlanNewYearsEve(newYearsDay), false)
  assert.equal(canPlanNewYearsEve(new Date(2027, 5, 15, 12)), false)
})

test('the home page has the band from the 26th until nothing is left to start', () => {
  assert.equal(showsNewYearsEveBand(december(23)), false)
  assert.equal(showsNewYearsEveBand(december(25, 23, 59)), false)
  assert.equal(showsNewYearsEveBand(december(26, 0, 0)), true)
  assert.equal(showsNewYearsEveBand(december(31, 21, 0)), true)
  assert.equal(showsNewYearsEveBand(december(31, 22, 5)), false)
  assert.equal(showsNewYearsEveBand(newYearsDay), false)
  // The same date in another month is not one of these days.
  assert.equal(showsNewYearsEveBand(new Date(2026, 10, 27, 12)), false)
})

test('the count is in nights, whatever the hour, and in words at the end', () => {
  assert.equal(newYearsEveCount(december(18, 0, 1)), '13 nights to go')
  assert.equal(newYearsEveCount(december(26, 0, 1)), '5 nights to go')
  assert.equal(newYearsEveCount(december(26, 23, 59)), '5 nights to go')
  assert.equal(newYearsEveCount(december(29)), '2 nights to go')
  assert.equal(newYearsEveCount(december(30)), 'Tomorrow night')
  assert.equal(newYearsEveCount(december(31, 0, 1)), 'Tonight')
  assert.equal(newYearsEveCount(december(31, 21)), 'Tonight')
})

test('each button opens the planner filled in for the night, with two stops', () => {
  for (const occasion of ['friends', 'date']) {
    const path = newYearsEvePath(december(23), occasion)
    assert.equal(path, `/?plan=${occasion}&day=2026-12-31&time=20:00&stops=2`)
    assert.deepEqual(readPlanLink(new URLSearchParams(path.slice(2)), december(23)), {
      occasion,
      start: { offset: 8, time: '20:00' },
      stopCount: 2,
    })
  }
  assert.match(newYearsEvePath(new Date(2027, 11, 20), 'date'), /day=2027-12-31/)
})
