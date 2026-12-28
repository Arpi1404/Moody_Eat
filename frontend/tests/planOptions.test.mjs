// The planner's answers, and "Change plan" starting from the last ones.
// Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  changedFields, cheaperFields, choiceFromRequest, laterFields, resolvePlan, shortfallMessage,
  startOnDay, startOnShow,
} = await loadSource('lib/planOptions.ts')

// Saturday 12 December 2026, 3:10 pm on the device.
const now = new Date(2026, 11, 12, 15, 10)

const dateNight = {
  location: '17.430,78.410',
  location_label: 'Jubilee Hills, Hyderabad',
  occasion: 'date',
  cost_estimate: 'splurge',
  people: 2,
  stop_count: 3,
  day_part: 'evening',
  start_date: '2026-12-12',
  start_time: '19:00',
  exclude_place_ids: ['ChIJa', 'ChIJb'],
}

test('a choice becomes the fields the server is sent', () => {
  const plan = resolvePlan(now, {
    occasion: 'friends',
    budget: 'mid',
    stopCount: 4,
    start: { offset: 1, time: '20:30' },
  })
  assert.deepEqual(plan.fields, {
    occasion: 'friends',
    cost_estimate: 'mid',
    people: 4,
    stop_count: 4,
    day_part: 'night',
    start_date: '2026-12-13',
    start_time: '20:30',
  })
  assert.equal(plan.stops, 4)
  assert.equal(plan.dayPart, 'night')
})

test("with no start chosen, it is the occasion's usual part of the day", () => {
  assert.deepEqual(startOnShow(now, 'date', null), { offset: 0, time: '17:30' })
  assert.deepEqual(startOnShow(now, 'friends', null), { offset: 0, time: '20:00' })
  // Solo is a morning thing, and this morning is over.
  assert.deepEqual(startOnShow(now, 'solo', null), { offset: 1, time: '10:00' })
})

test("a date moved to New Year's Eve starts at eight, unless a time was chosen", () => {
  // Saturday 26 December: the 31st is five days on.
  const now = new Date(2026, 11, 26, 15, 10)
  const usual = startOnShow(now, 'date', null)
  assert.deepEqual(usual, { offset: 0, time: '17:30' })
  // From half past five it would be over by nine.
  assert.deepEqual(startOnDay(now, 'date', usual, 5), { offset: 5, time: '20:00' })
  assert.deepEqual(startOnDay(now, 'date', { offset: 5, time: '20:00' }, 2), { offset: 2, time: '17:30' })

  assert.deepEqual(startOnDay(now, 'date', { offset: 0, time: '19:00' }, 5), { offset: 5, time: '19:00' })
  assert.deepEqual(startOnDay(now, 'date', { offset: 5, time: '21:00' }, 2), { offset: 2, time: '21:00' })
})

test('between other days, and for other company, the time on show stays', () => {
  const now = new Date(2026, 11, 26, 18, 10)
  assert.deepEqual(startOnDay(now, 'date', startOnShow(now, 'date', null), 2), { offset: 2, time: '18:30' })
  for (const [occasion, time] of [['friends', '20:00'], ['family', '13:00'], ['solo', '10:00']]) {
    assert.deepEqual(startOnDay(now, occasion, { offset: 1, time }, 5), { offset: 5, time })
    assert.deepEqual(startOnDay(now, occasion, { offset: 5, time }, 1), { offset: 1, time })
  }
})

test('on the evening before, too late for a date that night, it is offered eight as well', () => {
  const at = (hour, minute) => startOnShow(new Date(2026, 11, 30, hour, minute), 'date', null)
  assert.deepEqual(at(12, 0), { offset: 0, time: '17:30' })
  for (const [hour, minute] of [[19, 40], [22, 30]]) {
    assert.deepEqual(at(hour, minute), { offset: 1, time: '20:00' })
  }
  // Any other night, tomorrow is the usual half past five.
  assert.deepEqual(startOnShow(new Date(2026, 11, 29, 22, 30), 'date', null), { offset: 1, time: '17:30' })
})

test("on New Year's Eve itself a date is offered eight, then what is left of the night", () => {
  const at = (hour, minute) => startOnShow(new Date(2026, 11, 31, hour, minute), 'date', null)
  assert.deepEqual(at(11, 0), { offset: 0, time: '20:00' })
  assert.deepEqual(at(20, 10), { offset: 0, time: '20:30' })
  // Too late for tonight, and tomorrow is a day like any other.
  assert.deepEqual(at(22, 30), { offset: 1, time: '17:30' })
})

test('a family night holds three stops at most', () => {
  const plan = resolvePlan(now, {
    occasion: 'family',
    budget: 'cheap',
    stopCount: 4,
    start: { offset: 0, time: '20:00' },
  })
  assert.equal(plan.stops, 3)
  assert.equal(plan.fields.stop_count, 3)
  assert.equal(plan.fields.people, 4)
})

test('a request reads back as the choices it was made from', () => {
  const choice = choiceFromRequest(now, dateNight)
  assert.deepEqual(choice, {
    occasion: 'date',
    budget: 'splurge',
    stopCount: 3,
    start: { offset: 0, time: '19:00' },
  })
  // And sending those choices again changes nothing.
  assert.deepEqual(changedFields(dateNight, resolvePlan(now, choice).fields), [])
})

test('only what was changed is reported as changed', () => {
  const base = choiceFromRequest(now, dateNight)
  const fields = (over) => resolvePlan(now, { ...base, ...over }).fields
  assert.deepEqual(changedFields(dateNight, fields({ occasion: 'friends' })), ['occasion'])
  assert.deepEqual(changedFields(dateNight, fields({ budget: 'cheap' })), ['budget'])
  assert.deepEqual(changedFields(dateNight, fields({ stopCount: 2 })), ['stops'])
  assert.deepEqual(
    changedFields(dateNight, fields({ start: { offset: 0, time: '20:00' } })),
    ['when'],
  )
  assert.deepEqual(
    changedFields(dateNight, fields({ start: { offset: 2, time: '19:00' } })),
    ['when'],
  )
  assert.deepEqual(
    changedFields(dateNight, fields({ occasion: 'friends', budget: 'mid', stopCount: 4 })),
    ['occasion', 'budget', 'stops'],
  )
})

test('switching the occasion keeps the area and switches the head count', () => {
  const base = choiceFromRequest(now, dateNight)
  const next = { ...dateNight, ...resolvePlan(now, { ...base, occasion: 'friends' }).fields }
  assert.equal(next.location, dateNight.location)
  assert.equal(next.location_label, dateNight.location_label)
  assert.deepEqual(next.exclude_place_ids, dateNight.exclude_place_ids)
  assert.equal(next.occasion, 'friends')
  assert.equal(next.people, 4)
  assert.equal(next.start_time, '19:00')
  assert.equal(next.cost_estimate, 'splurge')
})

test('a start that has passed moves on, and counts as a change', () => {
  const later = new Date(2026, 11, 12, 19, 40)
  const choice = choiceFromRequest(later, dateNight)
  assert.deepEqual(choice.start, { offset: 0, time: '20:00' })
  assert.deepEqual(changedFields(dateNight, resolvePlan(later, choice).fields), ['when'])
})

test('a quest made on an earlier day starts from today', () => {
  const nextDay = new Date(2026, 11, 13, 9, 0)
  assert.deepEqual(choiceFromRequest(nextDay, dateNight).start, { offset: 0, time: '19:00' })
  // A day further off than the planner offers is brought back inside it.
  const farOff = { ...dateNight, start_date: '2027-03-01' }
  assert.equal(choiceFromRequest(now, farOff).start.offset, 13)
})

test('a request from before days and times existed still opens', () => {
  const old = { location: 'Indiranagar', occasion: 'friends', cost_estimate: 'mid', people: 4 }
  assert.deepEqual(choiceFromRequest(now, old), {
    occasion: 'friends',
    budget: 'mid',
    stopCount: 2,
    start: { offset: 0, time: '20:00' },
  })
  const odd = { ...old, start_time: '7pm', start_date: 'soon', stop_count: 9, day_part: 'evening' }
  assert.deepEqual(choiceFromRequest(now, odd), {
    occasion: 'friends',
    budget: 'mid',
    stopCount: 4,
    start: { offset: 0, time: '17:30' },
  })
})

test('a short plan gets a note; a full or empty one does not', () => {
  assert.equal(shortfallMessage(3, 3, '19:00'), undefined)
  assert.equal(shortfallMessage(4, 3, '19:00'), undefined)
  assert.equal(shortfallMessage(0, 3, '19:00'), undefined)
  assert.equal(
    shortfallMessage(2, 3, '19:00'),
    "Found 2 great stops — couldn't fill all 3 at this time and place.",
  )
  assert.equal(
    shortfallMessage(1, 3, '21:30'),
    "It's late, so fewer places are open: found 1 stop.",
  )
})

test('"Cheaper" is the same plan one budget lower', () => {
  assert.deepEqual(changedFields(dateNight, cheaperFields(now, dateNight, 'splurge')), ['budget'])
  assert.equal(cheaperFields(now, dateNight, 'splurge').cost_estimate, 'mid')
  // Asked for a splurge, and the area had none: one lower than what it got.
  assert.equal(cheaperFields(now, dateNight, 'mid').cost_estimate, 'cheap')
  assert.equal(cheaperFields(now, dateNight, 'cheap'), null)
})

test('"Later start" is an hour after the first stop, on a half hour', () => {
  const later = (firstStart, request = dateNight) => laterFields(now, request, firstStart)
  assert.equal(later('19:00').start_time, '20:00')
  assert.deepEqual(changedFields(dateNight, later('19:00')), ['when'])
  // The first stop can begin a little after the time that was asked for.
  assert.equal(later('19:20').start_time, '20:30')
  assert.equal(later('21:00').start_time, '22:00')
  assert.equal(later('21:10'), null)
  assert.equal(later('23:00'), null)
  assert.equal(later(''), null)
})

test('"Later start" never moves the plan to another day', () => {
  // Ten to ten: the last start of the day is still ahead. Twenty minutes on,
  // nothing starts today any more.
  assert.equal(laterFields(new Date(2026, 11, 12, 21, 50), dateNight, '19:00').start_time, '22:00')
  const lateNow = new Date(2026, 11, 12, 22, 10)
  assert.equal(laterFields(lateNow, dateNight, '19:00'), null)
  const tomorrow = { ...dateNight, start_date: '2026-12-13' }
  assert.equal(laterFields(lateNow, tomorrow, '19:00').start_date, '2026-12-13')
  // A tab left open: that evening is over.
  assert.equal(laterFields(new Date(2026, 11, 14, 9), dateNight, '19:00'), null)
})
