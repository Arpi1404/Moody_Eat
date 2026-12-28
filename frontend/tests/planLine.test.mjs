// What the card on a plan says about it. Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { planLine } = await loadSource('lib/planLine.ts')

// Tuesday 5 January 2027, noon.
const now = new Date(2027, 0, 5, 12, 0)

/** `next` is the way to the stop after: [minutes, 'walking' or 'driving']. */
const stop = (type, start, end, { hours, next, name, category } = {}) => ({
  category:
    category ??
    (type.endsWith('restaurant') ? 'restaurant' : type === 'bar' ? 'bar' : 'attraction'),
  time_block_start: `${start}:00`,
  time_block_end: `${end}:00`,
  travel_to_next_minutes: next?.[0] ?? null,
  travel_mode: next?.[1] ?? null,
  place: {
    name: name ?? `A long name for a ${type.replaceAll('_', ' ')} somewhere`,
    primary_type: type,
    opens_today: hours?.[0] ?? null,
    closes_today: hours?.[1] ?? null,
    open_24h_today: hours === 'always',
  },
})
const plan = (...stops) => ({ occasion: 'date', outing_date: '2027-01-05', stops })
const says = (quest, underway) => {
  const line = planLine(quest, now, underway)
  return line && line.lead + line.rest
}

const garden = (next, more) => stop('garden', '17:30', '18:30', { next, ...more })
const dinner = (more) =>
  stop('indian_restaurant', '19:00', '20:15', { hours: ['12:00', '23:30'], ...more })

test('two stops: how far, then how late', () => {
  assert.deepEqual(planLine(plan(garden([3, 'walking']), dinner()), now), {
    lead: 'Dinner is a 3 min walk',
    rest: ' from the garden and open till 11:30pm, so no rush.',
  })
  assert.equal(
    says(plan(garden([8, 'driving']), dinner())),
    'Dinner is an 8 min ride from the garden and open till 11:30pm, so no rush.',
  )
  assert.match(says(plan(garden([11, 'driving']), dinner())), /^Dinner is an 11 min ride/)
  assert.match(says(plan(garden([10, 'walking']), dinner())), /^Dinner is a 10 min walk/)
})

test('lunch is not something that is open: its restaurant is', () => {
  const lunch = stop('cafe_restaurant', '12:30', '13:30', { hours: ['11:00', '16:00'] })
  assert.equal(
    says(plan(stop('museum', '11:00', '12:15', { next: [5, 'walking'] }), lunch)),
    'Lunch is a 5 min walk from the museum. The restaurant is open till 4pm, so no rush.',
  )
  assert.equal(says(plan(lunch)), 'The restaurant is open till 4pm, so no rush.')
})

test('three stops or more: the longest way between two of them', () => {
  const cinema = (next) => stop('movie_theater', '20:30', '22:30', { next })
  assert.equal(
    says(plan(garden([3, 'walking']), dinner({ next: [6, 'walking'] }), cinema())),
    'You can walk the whole way, 6 min at most between stops.',
  )
  assert.equal(
    says(plan(garden([4, 'driving']), dinner({ next: [6, 'walking'] }), cinema())),
    'One 4 min ride, from the garden to dinner, and the rest is on foot.',
  )
  assert.equal(
    says(plan(garden([4, 'driving']), dinner({ next: [9, 'driving'] }), cinema())),
    'The longest ride is 9 min, from dinner to the cinema.',
  )
})

test('a place that closes soon after goes first', () => {
  // An hour and a quarter from seven, and shut at twenty past eight.
  const early = dinner({ hours: ['12:00', '20:20'] })
  assert.equal(
    says(plan(garden([3, 'walking']), early)),
    "The restaurant closes at 8:20pm, so start on time. It's a 3 min walk from the garden.",
  )
  assert.equal(
    says(plan(garden([3, 'walking'], { hours: ['06:00', '18:45'] }), dinner())),
    'The garden closes at 6:45pm, so start on time. Dinner is a 3 min walk from there.',
  )
})

test('a place that is shut for part of the visit is one to check', () => {
  assert.equal(
    says(plan(garden([3, 'walking'], { hours: ['06:00', '18:00'] }), dinner())),
    "Check the garden's hours: it's listed as open 6am to 6pm, and you'd be there 5:30pm to 6:30pm.",
  )
  const tooEarly = stop('bar', '16:00', '17:00', { hours: ['17:00', '01:00'] })
  assert.equal(
    says(plan(tooEarly)),
    "Check the bar's hours: it's listed as open 5pm to 1am, and you'd be there 4pm to 5pm.",
  )
})

test('a night that lasts until the bar closes is no hurry', () => {
  const bar = stop('bar', '22:00', '00:30', { hours: ['17:00', '01:00'] })
  assert.equal(
    says(plan(dinner({ next: [4, 'driving'] }), bar)),
    'The bar is a 4 min ride from dinner and open till 1am, so no rush.',
  )
})

test('opening hours past midnight, at midnight, at noon and round the clock', () => {
  const late = (start, end, closes) =>
    says(plan(stop('cafe', start, end, { hours: ['08:00', closes] })))
  assert.equal(late('23:00', '23:40', '02:00'), 'The café is open till 2am, so no rush.')
  assert.equal(late('00:15', '00:55', '02:30'), 'The café is open till 2:30am, so no rush.')
  assert.equal(late('20:00', '21:00', '00:00'), 'The café is open till midnight, so no rush.')
  assert.equal(late('09:00', '09:40', '12:00'), 'The café is open till noon, so no rush.')
  assert.equal(
    says(plan(stop('monument', '20:00', '20:30', { hours: 'always' }))),
    'The monument is open 24 hours, so no rush.',
  )
})

test('no opening hours when the ones we have may not count', () => {
  const quest = plan(garden([3, 'walking']), dinner())
  const way = 'Dinner is a 3 min walk from the garden.'
  assert.equal(says({ ...quest, outing_date: null }), way)
  // Over, and Christmas Day.
  assert.equal(says({ ...quest, outing_date: '2027-01-04' }), way)
  assert.equal(says({ ...quest, outing_date: '2027-12-25' }), way)
})

test('under way: no advice about setting off', () => {
  assert.equal(
    says(plan(garden([3, 'walking']), dinner()), true),
    'Dinner is a 3 min walk from the garden and open till 11:30pm.',
  )
  assert.equal(
    says(plan(garden([3, 'walking']), dinner({ hours: ['12:00', '20:20'] })), true),
    "The restaurant closes at 8:20pm. It's a 3 min walk from the garden.",
  )
})

test('two of a kind go by name, or by number when the name is long', () => {
  const cafe = (start, end, more) => stop('cafe', start, end, more)
  assert.equal(
    says(
      plan(
        cafe('17:00', '18:00', { name: 'Araku - Specialty Coffee, Indiranagar', next: [2, 'walking'] }),
        cafe('18:15', '19:00'),
      ),
    ),
    'Stop 2 is a 2 min walk from Araku.',
  )
  // Nobody knows what "the tourist attraction" would be.
  assert.equal(
    says(plan(stop('tourist_attraction', '16:00', '17:00', { name: 'Bugle Rock', next: [5, 'walking'] }), dinner())),
    'Dinner is a 5 min walk from Bugle Rock and open till 11:30pm, so no rush.',
  )
})

test('drinks at a restaurant are at a restaurant', () => {
  const drinks = stop('indian_restaurant', '21:00', '22:30', { category: 'bar', next: [3, 'walking'] })
  assert.doesNotMatch(says(plan(drinks, stop('park', '22:45', '23:15'))), /the bar/)
})

test('with little to go by it still has something true to say', () => {
  assert.equal(says(plan()), null)
  assert.equal(says(plan(garden())), 'Just the one stop, at 5:30pm.')
  // The way to a stop someone just added is not worked out yet.
  assert.equal(
    says(plan(garden([3, 'walking']), stop('park', '18:45', '19:15'), stop('lake', '19:30', '20:00'))),
    '3 stops, from 5:30pm to 8pm.',
  )
})
