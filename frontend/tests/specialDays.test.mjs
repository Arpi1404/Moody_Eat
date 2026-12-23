// Christmas, New Year's Eve and New Year's Day on a quest page. Run with
// `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { outingDayLabel, specialDayNote } = await loadSource('lib/specialDays.ts')

// Wednesday 23 December 2026, on the device's own clock.
const now = new Date(2026, 11, 23, 12)
const on = (month, day, hour = 12, year = 2026) => new Date(year, month - 1, day, hour)

const stop = (start, end) => ({ time_block_start: start, time_block_end: end })
const quest = (outing_date, ...stops) => ({
  outing_date,
  stops: stops.length ? stops : [stop('12:00:00', '13:00:00'), stop('13:05:00', '13:45:00')],
})

test('the day chip names the day beside today, tomorrow or the date', () => {
  assert.equal(outingDayLabel('2026-12-31', now), "New Year's Eve, Thu 31 Dec")
  assert.equal(outingDayLabel('2026-12-31', on(12, 30)), "Tomorrow, New Year's Eve")
  assert.equal(outingDayLabel('2026-12-31', on(12, 31, 23)), "Today, New Year's Eve")
  assert.equal(outingDayLabel('2026-12-24', now), 'Tomorrow, Christmas Eve')
  assert.equal(outingDayLabel('2026-12-25', now), 'Christmas Day, Fri 25 Dec')
  assert.equal(outingDayLabel('2027-01-01', now), "New Year's Day, Fri 1 Jan")
})

test('any other day, and a quest without one, reads as it always did', () => {
  assert.equal(outingDayLabel('2026-12-23', now), 'Today')
  assert.equal(outingDayLabel('2026-12-30', now), 'Wed 30 Dec')
  for (const none of [undefined, null, 'next week']) {
    assert.equal(outingDayLabel(none, now), null)
  }
})

const TICKETS =
  "New Year's Eve: expect entry tickets, set menus and full tables. Call each place before you go."
const COUNTDOWN =
  "Your last stop runs until midnight or later, so you're there for the countdown. "

test("New Year's Eve says to expect tickets, and the countdown when they are there for it", () => {
  const dinner = stop('20:00:00', '21:00:00')
  const ending = (start, end) => specialDayNote(quest('2026-12-31', dinner, stop(start, end)), now)
  assert.equal(ending('21:05:00', '22:20:00'), TICKETS)
  assert.equal(ending('21:05:00', '23:59:00'), TICKETS)
  assert.equal(ending('21:05:00', '00:00:00'), COUNTDOWN + TICKETS)
  assert.equal(ending('21:05:00', '00:15:00'), COUNTDOWN + TICKETS)
  // Between two stops at midnight, they are at neither.
  assert.equal(ending('00:10:00', '00:55:00'), TICKETS)
  assert.equal(specialDayNote({ outing_date: '2026-12-31', stops: [] }, now), TICKETS)
})

test('Christmas and New Year\'s Day each have their own line', () => {
  assert.equal(
    specialDayNote(quest('2026-12-24'), now),
    'Christmas Eve: some places close early or serve a set menu. Call before you go.',
  )
  assert.equal(
    specialDayNote(quest('2026-12-25'), now),
    'Christmas Day: some places close early or serve a set menu. Call before you go.',
  )
  assert.equal(
    specialDayNote(quest('2027-01-01'), now),
    "New Year's Day: some places open late. Call before you go.",
  )
  // Midnight is only the point on one of these nights.
  assert.doesNotMatch(
    specialDayNote(quest('2026-12-24', stop('23:00:00', '00:15:00')), now),
    /countdown/,
  )
})

test('the note goes once the day has passed, and other days have none', () => {
  assert.equal(specialDayNote(quest('2026-12-31'), on(12, 31, 23)), TICKETS)
  assert.equal(specialDayNote(quest('2026-12-31'), on(1, 1, 0, 2027)), null)
  assert.equal(specialDayNote(quest('2026-12-24'), on(12, 25)), null)
  assert.equal(specialDayNote(quest('2026-12-30'), now), null)
  assert.equal(specialDayNote(quest(undefined), now), null)
  assert.equal(specialDayNote(quest(null), now), null)
})
