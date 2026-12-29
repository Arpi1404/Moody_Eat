// The planner's day and start time choices. Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  dayChoices,
  dayLabel,
  isoDay,
  keepStartValid,
  maxStopsFor,
  planDayPart,
  shownTimes,
  specialDay,
  spokenDayPart,
  startForDayPart,
  timeChoices,
  timeLabel,
} = await loadSource('lib/startTime.ts')

// Saturday 28 November 2026, on the device's own clock.
const at = (h, m = 0) => new Date(2026, 10, 28, h, m)

test('today offers only the times not yet past, every half hour to 10 pm', () => {
  assert.deepEqual(timeChoices(at(17, 5), 0).slice(0, 3), ['17:30', '18:00', '18:30'])
  assert.equal(timeChoices(at(17, 5), 0).at(-1), '22:00')
  assert.deepEqual(timeChoices(at(17, 30), 0)[0], '17:30')
  assert.deepEqual(timeChoices(at(5, 0), 0)[0], '07:00')
  // Another day offers the whole day.
  assert.equal(timeChoices(at(17, 5), 1)[0], '07:00')
  assert.equal(timeChoices(at(17, 5), 1).length, 31)
})

test('today is offered until nothing can start any more', () => {
  assert.equal(dayChoices(at(21, 50))[0].disabled, false)
  assert.equal(dayChoices(at(22, 1))[0].disabled, true)
  // Today and the thirteen days after it.
  assert.equal(dayChoices(at(22, 1)).length, 14)
})

test('days are named the way people say them, rolling over the month', () => {
  assert.equal(dayLabel(at(9), 0), 'Today')
  assert.equal(dayLabel(at(9), 1), 'Tomorrow')
  assert.equal(dayLabel(at(9), 2), 'Mon 30 Nov')
  assert.equal(dayLabel(at(9), 3), 'Tue 1 Dec')
  assert.equal(isoDay(at(23, 59), 3), '2026-12-01')
  assert.equal(isoDay(new Date(2026, 11, 30, 10), 2), '2027-01-01')
})

test('four days of the year end are called by their names', () => {
  assert.equal(specialDay(12, 24), 'Christmas Eve')
  assert.equal(specialDay(12, 25), 'Christmas Day')
  assert.equal(specialDay(12, 31), "New Year's Eve")
  assert.equal(specialDay(1, 1), "New Year's Day")
  for (const [month, day] of [[12, 23], [12, 26], [12, 30], [1, 2], [11, 24], [1, 31]]) {
    assert.equal(specialDay(month, day), null)
  }

  const labels = (now) => dayChoices(now).map((d) => d.label)
  const from23 = labels(new Date(2026, 11, 23, 12))
  // The day after today stays "Tomorrow", whatever else it is.
  assert.deepEqual(from23.slice(0, 4), ['Today', 'Tomorrow', 'Christmas Day (Fri)', 'Sat 26 Dec'])
  assert.deepEqual(from23.slice(7, 10), ['Wed 30 Dec', "New Year's Eve (Thu)", "New Year's Day (Fri)"])
  assert.equal(from23.at(-1), 'Tue 5 Jan')
  assert.equal(labels(new Date(2026, 11, 22, 12))[2], 'Christmas Eve (Thu)')
  assert.deepEqual(labels(new Date(2026, 11, 31, 12)).slice(0, 2), ['Today', 'Tomorrow'])
})

test('a day part button starts at its usual time, or the next one left today', () => {
  assert.deepEqual(startForDayPart(at(9), 0, 'evening'), { offset: 0, time: '17:30' })
  // At 6:10 pm the evening is not over: 6:30 pm.
  assert.deepEqual(startForDayPart(at(18, 10), 0, 'evening'), { offset: 0, time: '18:30' })
  // The morning is over at 3 pm: tomorrow morning.
  assert.deepEqual(startForDayPart(at(15), 0, 'morning'), { offset: 1, time: '10:00' })
  // Night after 10 pm: tomorrow.
  assert.deepEqual(startForDayPart(at(22, 5), 0, 'night'), { offset: 1, time: '20:00' })
})

test('a chosen start that has passed while the sheet was open moves on', () => {
  assert.deepEqual(keepStartValid(at(17, 40), { offset: 0, time: '17:30' }), { offset: 0, time: '18:00' })
  assert.deepEqual(keepStartValid(at(17, 40), { offset: 1, time: '09:00' }), { offset: 1, time: '09:00' })
  assert.deepEqual(keepStartValid(at(22, 30), { offset: 0, time: '20:00' }), { offset: 1, time: '20:00' })
})

test('the highlighted button and the plan follow the engine', () => {
  assert.equal(spokenDayPart('11:30'), 'morning')
  assert.equal(spokenDayPart('16:59'), 'afternoon')
  assert.equal(spokenDayPart('19:30'), 'evening')
  assert.equal(spokenDayPart('20:00'), 'night')
  assert.equal(planDayPart('11:00'), 'morning')
  assert.equal(planDayPart('14:30'), 'afternoon')
  assert.equal(planDayPart('18:00'), 'evening')
  assert.equal(planDayPart('18:30'), 'night')
})

test('a family night holds three stops; everything else four', () => {
  assert.equal(maxStopsFor('family', '20:00'), 3)
  assert.equal(maxStopsFor('family', '18:30'), 3)
  assert.equal(maxStopsFor('family', '17:30'), 4)
  assert.equal(maxStopsFor('date', '21:00'), 4)
})

test('times read as a person says them', () => {
  assert.equal(timeLabel('07:00'), '7 am')
  assert.equal(timeLabel('12:30'), '12:30 pm')
  assert.equal(timeLabel('19:30'), '7:30 pm')
  assert.equal(timeLabel('22:00'), '10 pm')
})

test('a quest names its day: today, tomorrow, else weekday and date', async () => {
  const { questDayLabel } = await loadSource('lib/startTime.ts')
  assert.equal(questDayLabel('2026-11-28', at(9)), 'Today')
  assert.equal(questDayLabel('2026-11-29', at(23, 59)), 'Tomorrow')
  assert.equal(questDayLabel('2026-12-03', at(9)), 'Thu 3 Dec')
  // A day already gone is still named, not called "Today".
  assert.equal(questDayLabel('2026-11-27', at(9)), 'Fri 27 Nov')
  // Quests from before the field, or a bad value: no label.
  assert.equal(questDayLabel(undefined, at(9)), null)
  assert.equal(questDayLabel(null, at(9)), null)
  assert.equal(questDayLabel('next week', at(9)), null)
})

test('the picture people post names the day, and says tonight only when it is', async () => {
  const { pictureDayLine } = await loadSource('lib/startTime.ts')
  const line = (day, start) => pictureDayLine(day, start, at(9))
  assert.equal(line('2026-11-28', '17:30:00'), "Tonight's food quest")
  assert.equal(line('2026-11-28', '11:00'), "Today's food quest")
  // "Tomorrow" would be wrong by the time a friend sees it.
  assert.equal(line('2026-11-29', '17:30'), 'Food quest · Sun 29 Nov')
  assert.equal(line('2026-12-03', '09:00'), 'Food quest · Thu 3 Dec')
  // A ready-made plan has no day of its own.
  assert.equal(line(null, '19:00'), "Tonight's food quest")
  assert.equal(line(undefined, '08:00:00'), "Today's food quest")
  assert.equal(line(undefined, undefined), "Tonight's food quest")
  // One made from a card may be about a museum.
  assert.equal(pictureDayLine('2026-11-28', '11:00', at(9), 'quest'), "Today's quest")
  assert.equal(pictureDayLine('2026-12-03', '11:00', at(9), 'quest'), 'Quest · Thu 3 Dec')
})

const block = (start, end) => ({ time_block_start: start, time_block_end: end })
const minutes = (hhmm) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5))
const clock = (n) =>
  `${String(Math.floor(n / 60) % 24).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}:00`

test('a stop is shown in fives: the start goes up, the end goes down', () => {
  assert.deepEqual(shownTimes(block('18:53:00', '21:33:00')), { start: '18:55', end: '21:30' })
  assert.deepEqual(shownTimes(block('19:00:00', '20:15:00')), { start: '19:00', end: '20:15' })
  assert.deepEqual(shownTimes(block('19:01', '20:19')), { start: '19:05', end: '20:15' })
})

test('past midnight the shown times still follow each other', () => {
  assert.deepEqual(shownTimes(block('22:41:00', '00:57:00')), { start: '22:45', end: '00:55' })
  assert.deepEqual(shownTimes(block('23:58:00', '01:02:00')), { start: '00:00', end: '01:00' })
  assert.deepEqual(shownTimes(block('22:00:00', '00:03:00')), { start: '22:00', end: '00:00' })
  assert.deepEqual(shownTimes(block('22:00:00', '00:00:00')), { start: '22:00', end: '00:00' })
})

test('a stop of a few minutes never ends before it starts', () => {
  assert.deepEqual(shownTimes(block('18:01:00', '18:04:00')), { start: '18:05', end: '18:05' })
  assert.deepEqual(shownTimes(block('18:00:00', '18:00:00')), { start: '18:00', end: '18:00' })
  assert.deepEqual(shownTimes({ time_block_start: '18:01:00' }), { start: '18:05', end: '18:05' })
})

test('whatever the exact minutes, two stops never overlap and the walk still fits', () => {
  for (let from = 0; from < 5; from++) {
    for (let stay = 30; stay < 40; stay++) {
      for (let walk = 0; walk < 12; walk++) {
        const end = 18 * 60 + from + stay
        const first = shownTimes(block(clock(18 * 60 + from), clock(end)))
        const next = shownTimes(block(clock(end + walk), clock(end + walk + 60)))
        const gap = minutes(next.start) - minutes(first.end)
        assert.ok(gap >= walk && gap < walk + 9, `${from} ${stay} ${walk}: ${gap}`)
      }
    }
  }
})
