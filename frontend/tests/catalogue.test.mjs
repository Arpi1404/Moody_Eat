// What the home page says about a catalogue quest, and which ones it shows
// first. Run with `npm test`.

import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  cardLabel,
  costText,
  durationText,
  exampleLine,
  heroQuests,
  leadStop,
  lengthText,
  readyLine,
  shortStopName,
  startText,
  stopNames,
} = await loadSource('lib/catalogue.ts')
const { closedTodayLine, indiaWeekday } = await loadSource('lib/closedDays.ts')
const { shownTimes } = await loadSource('lib/startTime.ts')

// The real catalogue, as the API serves it.
const snapshot = JSON.parse(
  await readFile(new URL('../scripts/curated-snapshot.json', import.meta.url), 'utf8'),
)

const quest = (id, start, names = ['Cafe', 'Park'], extra = {}) => ({
  id,
  title: `Quest ${id}`,
  occasion: 'date',
  total_duration_minutes: 210,
  total_cost_estimate: 'cheap',
  stops: names.map((name) => ({
    time_block_start: `${start}:00`,
    place: { provider_id: `${id}-${name}`, name },
  })),
  ...extra,
})

/** A moment given on India's clock. 28 Nov 2026 is a Saturday. */
const india = (day, time) => new Date(`2026-11-${day}T${time}:00+05:30`)
const tomorrowOf = (now) => new Date(now.getTime() + 24 * 60 * 60 * 1000)
/** The minute of the day a quest starts at. */
const startsAt = (q) => {
  const [hour, minute] = q.stops[0].time_block_start.split(':').map(Number)
  return hour * 60 + minute
}

test('cost is the rupee range per person when there is one, else the tier', () => {
  const q = quest('a', '18:00')
  assert.equal(costText(q), '₹ Cheap')
  const priced = { ...q, est_total_per_person_min_inr: 400, est_total_per_person_max_inr: 800 }
  assert.equal(costText(priced), '≈₹400–800/person')
  const free = { ...q, est_total_per_person_min_inr: 0, est_total_per_person_max_inr: 0 }
  assert.equal(costText(free), 'Free')
})

test('durations and start times read plainly', () => {
  assert.equal(durationText(240), '4h')
  assert.equal(durationText(210), '3h 30m')
  assert.equal(durationText(45), '45m')
  // Times are whole minutes by the time they are read.
  assert.equal(durationText(119.6), '2h')
  assert.equal(startText(quest('a', '18:00')), '6 pm')
  assert.equal(startText(quest('a', '16:30')), '4:30 pm')
  assert.equal(startText(quest('a', '07:05')), '7:05 am')
  assert.equal(startText(quest('a', '12:00')), '12 pm')
  assert.equal(startText({ ...quest('a', '12:00'), stops: [] }), null)
})

test('the length is the one the times on show add up to', () => {
  const planned = (...blocks) => ({
    ...quest('a', '18:00'),
    total_duration_minutes: 999,
    stops: blocks.map(([start, end]) => ({ time_block_start: start, time_block_end: end })),
  })
  assert.equal(lengthText(planned(['17:30:00', '18:57:00'], ['19:00:00', '20:57:00'])), '3h 25m')
  assert.equal(lengthText(planned(['17:32:00', '20:57:00'])), '3h 20m')
  assert.equal(lengthText(planned(['21:00:00', '23:10:00'], ['23:20:00', '00:33:00'])), '3h 30m')
  // Without readable times it is the stored length, in fives as well.
  assert.equal(lengthText({ ...quest('a', '18:00'), total_duration_minutes: 207 }), '3h 25m')
  assert.equal(lengthText({ ...quest('a', '18:00'), stops: [], total_duration_minutes: 60 }), '1h')
  for (const q of snapshot.cities.flatMap((c) => c.quests)) {
    assert.equal(lengthText(q), durationText(Math.floor(q.total_duration_minutes / 5) * 5), q.title)
  }
})

test('a stop list drops a bracket that repeats the name, and nothing else', () => {
  assert.equal(shortStopName('MTR (Mavalli Tiffin Rooms)'), 'MTR')
  assert.equal(shortStopName('Bull Temple (Dodda Basavana Gudi)'), 'Bull Temple')
  assert.equal(shortStopName('Paradise Biryani — Secunderabad'), 'Paradise Biryani — Secunderabad')
  assert.equal(shortStopName('(Untitled)'), '(Untitled)')
  assert.deepEqual(stopNames(quest('a', '18:00', ['One', 'Two (Annexe)', 'Three'])), [
    'One',
    'Two',
    'Three',
  ])
})

test('the lead photo is the first stop unless the quest names another', () => {
  const q = quest('a', '18:00', ['Lake', 'Bistro', 'Cafe'])
  assert.equal(leadStop(q).place.name, 'Lake')
  const named = { ...q, photo_stop: { stop_index: 1, place_id: 'a-Bistro' } }
  assert.equal(leadStop(named).place.name, 'Bistro')
  // It follows the place when stops move, and falls back when it has gone.
  const moved = { ...named, stops: [q.stops[1], q.stops[0]] }
  assert.equal(leadStop(moved).place.name, 'Bistro')
  const gone = { ...named, stops: [q.stops[0], q.stops[2]] }
  assert.equal(leadStop(gone).place.name, 'Lake')
  assert.equal(leadStop({ ...q, stops: [] }), undefined)
})

test('a card is read out in the order it is seen', () => {
  const q = quest('a', '18:00', ['Lake', 'MTR (Mavalli Tiffin Rooms)'], {
    audience_line: 'For a date that wants a plan, not a queue.',
    closed_days: [{ day: 'monday', stop_index: 1, place_id: 'a-MTR (Mavalli Tiffin Rooms)' }],
  })
  assert.equal(
    cardLabel(q, 'tuesday'),
    'Quest a. Date quest. For a date that wants a plan, not a queue. ' +
      'Stops in order: Lake, then MTR. 3h 30m, ₹ Cheap. Not on Mondays.',
  )
  assert.equal(
    cardLabel(q, 'monday'),
    'Quest a. Date quest. For a date that wants a plan, not a queue. ' +
      'Stops in order: Lake, then MTR. 3h 30m, ₹ Cheap. ' +
      'MTR (Mavalli Tiffin Rooms) is closed today. Not on Mondays.',
  )
  // The preview says the day it is ready for, and never that a stop is shut on
  // a day it is not offered for.
  assert.equal(
    cardLabel(q, null, {
      withAudience: false,
      when: readyLine({ quest: q, day: 'tomorrow' }, ', '),
    }),
    'Quest a. Date quest. Stops in order: Lake, then MTR. Ready for tomorrow, starts 6 pm. ' +
      '3h 30m, ₹ Cheap. Not on Mondays.',
  )
})

test('the first card says which day it is ready for', () => {
  const line = (start, day) => readyLine({ quest: quest('a', start), day })
  assert.equal(line('19:00', 'today'), 'Ready for tonight · starts 7 pm')
  assert.equal(line('17:00', 'today'), 'Ready for tonight · starts 5 pm')
  assert.equal(line('16:30', 'today'), 'Ready for today · starts 4:30 pm')
  assert.equal(line('07:30', 'today'), 'Ready for today · starts 7:30 am')
  assert.equal(line('19:00', 'tomorrow'), 'Ready for tomorrow · starts 7 pm')
  const unread = { ...quest('a', '19:00'), stops: [{ place: { name: 'Cafe' } }] }
  assert.equal(readyLine({ quest: unread, day: 'today' }), 'Ready for today')
})

test('someone in another city is told where the example is from', () => {
  assert.equal(exampleLine('Hyderabad'), 'An example from Hyderabad')
})

const mixed = [
  quest('morning', '07:30'),
  quest('noon', '13:45'),
  quest('late-afternoon', '16:30'),
  quest('evening', '18:00'),
  quest('late', '19:30'),
]

/** "evening today", for each first card a week of arrivals at this time sees. */
const firstCards = (quests, time) => {
  const seen = new Set()
  for (const day of ['23', '24', '25', '26', '27', '28', '29']) {
    const [first] = heroQuests(quests, india(day, time))
    seen.add(`${first.quest.id} ${first.day}`)
  }
  return [...seen].sort()
}

test('the first card can still happen today, or is one for tomorrow', () => {
  const at = (time) => firstCards(mixed, time)
  assert.deepEqual(at('07:00'), ['morning today'])
  assert.deepEqual(at('07:30'), ['morning today'])
  // Half an hour late for the morning one.
  assert.deepEqual(at('08:00'), ['late-afternoon today', 'noon today'])
  assert.deepEqual(at('12:00'), ['late-afternoon today', 'noon today'])
  assert.deepEqual(at('16:00'), ['evening today', 'late today', 'late-afternoon today'])
  assert.deepEqual(at('19:00'), ['late today'])
  // Nothing is left tonight: an evening again, and it says tomorrow.
  const tomorrow = ['evening tomorrow', 'late tomorrow', 'late-afternoon tomorrow']
  assert.deepEqual(at('19:31'), tomorrow)
  assert.deepEqual(at('23:53'), tomorrow)
  // Past midnight that evening is today's.
  assert.deepEqual(at('02:00'), ['late today'])
})

test('when nothing suits the hour, another quest is shown', () => {
  const first = (quests, now) => {
    const [pick] = heroQuests(quests, now)
    return pick && `${pick.quest.id} ${pick.day}`
  }
  const evening = [quest('y', '18:00')]
  assert.equal(first(evening, india('28', '07:00')), 'y today')
  assert.equal(first([quest('m', '07:30')], india('28', '19:00')), 'm tomorrow')
  assert.equal(first([], india('28', '19:00')), undefined)
  assert.equal(first([{ ...quest('e', '18:00'), stops: [] }], india('28', '19:00')), undefined)
})

test('everyone gets the same first card through that part of a day', () => {
  const evenings = [quest('x', '18:00'), quest('y', '18:15'), quest('z', '18:30')]
  const first = (quests, now) => heroQuests(quests, now)[0].quest.id
  const pick = first(evenings, india('28', '15:00'))
  assert.equal(first([...evenings].reverse(), india('28', '17:59')), pick)
  // The same instant from a device in another time zone.
  assert.equal(first(evenings, new Date('2026-11-28T04:30:00-05:00')), pick)
  // It moves on the next day.
  assert.notEqual(first(evenings, india('29', '15:00')), pick)
})

test('the first card stays put until its own start goes by', () => {
  const evenings = [quest('x', '18:00'), quest('y', '19:00'), quest('z', '20:00')]
  for (const day of ['23', '24', '25']) {
    let was = null
    for (let minute = 16 * 60; minute < 20 * 60; minute += 5) {
      const clock = `${Math.floor(minute / 60)}:${String(minute % 60).padStart(2, '0')}`
      const [{ quest: now }] = heroQuests(evenings, india(day, clock))
      if (was && was.id !== now.id) {
        assert.ok(startsAt(was) < minute, `day ${day} ${clock}: ${was.id} to ${now.id}`)
      }
      was = now
    }
  }
})

test('a quest with a stop shut today is offered for tomorrow, or not at all', () => {
  const shutOn = (id, ...days) =>
    quest(id, '18:00', ['Museum'], {
      closed_days: days.map((day) => ({ day, stop_index: 0, place_id: `${id}-Museum` })),
    })
  const list = (quests, now) => heroQuests(quests, now).map((p) => `${p.quest.id} ${p.day}`)
  // The 30th is a Monday.
  const monday = india('30', '17:00')
  assert.deepEqual(list([shutOn('mon', 'monday'), quest('open', '18:00')], monday), [
    'open today',
    'mon tomorrow',
  ])
  assert.deepEqual(list([shutOn('both', 'monday', 'tuesday')], monday), [])
  // Gone by today and shut tomorrow.
  assert.deepEqual(list([shutOn('tue', 'tuesday')], india('30', '18:01')), [])
  assert.deepEqual(list([{ ...quest('none', '18:00'), stops: [] }], monday), [])
})

test('with the real catalogue, no card is ever for a time gone by or a shut stop', () => {
  for (const city of snapshot.cities) {
    for (let day = 23; day <= 29; day++) {
      for (let hour = 0; hour < 24; hour++) {
        const now = india(day, `${String(hour).padStart(2, '0')}:53`)
        const picks = heroQuests(city.quests, now)
        const at = `${city.key} ${day} ${hour}:53`
        assert.ok(picks.length >= 2, at)
        assert.equal(new Set(picks.map((p) => p.quest.id)).size, picks.length, at)
        for (const pick of picks) {
          const on = pick.day === 'today' ? now : tomorrowOf(now)
          assert.equal(closedTodayLine(pick.quest, indiaWeekday(on)), null, `${at} ${pick.quest.title}`)
          if (pick.day === 'today') {
            assert.ok(startsAt(pick.quest) >= hour * 60 + 53, `${at} ${pick.quest.title}`)
          }
        }
        // Today's come before tomorrow's.
        const days = picks.map((p) => p.day).join()
        assert.match(days, /^(today,?)*(tomorrow,?)*$/, at)
      }
    }
  }
})

test('every real quest has what its card shows', () => {
  for (const q of snapshot.cities.flatMap((c) => c.quests)) {
    assert.ok(q.audience_line, q.title)
    assert.ok(startText(q), q.title)
    // In fives, and each stop after the one before it.
    const times = q.stops.flatMap((s) => Object.values(shownTimes(s)))
    assert.ok(times.every((t) => /[05]$/.test(t)), q.title)
    assert.deepEqual(times, [...times].sort(), q.title)
    assert.ok(leadStop(q), q.title)
    assert.ok(stopNames(q).length >= 2 && stopNames(q).length <= 4, q.title)
  }
})

// ── The highlight rotates ─────────────────────────────────────────────────────

const withOccasion = (id, start, occasion, extra = {}) =>
  quest(id, start, ['Cafe', 'Park'], { occasion, ...extra })

const ids = (picks) => picks.map((p) => p.quest.id)

test('the rotation lists every quest once, today first', () => {
  const quests = [
    withOccasion('a', '18:00', 'date'),
    withOccasion('b', '18:30', 'friends'),
    withOccasion('c', '07:30', 'solo'),
    withOccasion('d', '12:00', 'date'),
    withOccasion('e', '20:00', 'friends'),
  ]
  for (const day of ['23', '24', '25', '26', '27']) {
    const picks = heroQuests(quests, india(day, '17:00'))
    assert.deepEqual(ids(picks).sort(), ['a', 'b', 'c', 'd', 'e'])
    assert.deepEqual(ids(picks.slice(0, 3)).sort(), ['a', 'b', 'e'])
    assert.deepEqual(picks.map((p) => p.day), ['today', 'today', 'today', 'tomorrow', 'tomorrow'])
  }
  assert.deepEqual(heroQuests([], india('28', '19:00')), [])
})

test('neighbours differ in occasion when that can be avoided', () => {
  const quests = [
    withOccasion('a', '18:00', 'date'),
    withOccasion('b', '18:00', 'date'),
    withOccasion('c', '18:00', 'date'),
    withOccasion('d', '18:00', 'friends'),
    withOccasion('e', '18:00', 'friends'),
    withOccasion('f', '18:00', 'friends'),
  ]
  for (const day of ['23', '24', '25', '26', '27', '28']) {
    // All of them today, and all of them tomorrow.
    for (const time of ['17:00', '18:30']) {
      const picks = heroQuests(quests, india(day, time))
      assert.equal(picks.length, 6)
      for (let i = 1; i < picks.length; i++) {
        assert.notEqual(picks[i].quest.occasion, picks[i - 1].quest.occasion, `${day} ${time} at ${i}`)
      }
    }
  }
})

test('the first card for tomorrow is not the occasion of the last one for today', () => {
  const quests = [
    withOccasion('tonight', '20:00', 'date'),
    withOccasion('x', '10:00', 'date'),
    withOccasion('y', '10:00', 'solo'),
  ]
  for (const day of ['23', '24']) {
    assert.deepEqual(ids(heroQuests(quests, india(day, '19:00'))), ['tonight', 'y', 'x'])
  }
})

test('the same inputs give the same rotation, whatever order the quests came in', () => {
  const quests = ['a', 'b', 'c', 'd', 'e'].map((id, i) =>
    withOccasion(id, `${10 + i * 2}:00`, i % 2 ? 'date' : 'solo'),
  )
  const now = india('26', '13:00')
  assert.deepEqual(heroQuests(quests, now), heroQuests(quests, now))
  assert.deepEqual(ids(heroQuests([...quests].reverse(), now)), ids(heroQuests(quests, now)))
})
