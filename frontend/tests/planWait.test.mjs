// What the planner says while a plan is being built.
// Run with `npm test`.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { WAIT_STEPS_MS, waitLines, waitTitle } = await loadSource('lib/planWait.ts')
const { cardOf } = await loadSource('lib/questCards.ts')

const evening = {
  occasion: 'date',
  area: 'Banjara Hills, Hyderabad',
  dayPart: 'evening',
  time: '17:30',
  stops: 2,
}
const firstLine = (area) => waitLines({ ...evening, area })[0]

test('the lines are about the plan that was asked for', () => {
  assert.deepEqual(waitLines(evening), [
    'Looking around Banjara Hills',
    "Checking what's open from 5:30 pm",
    'Working out the way between stops',
  ])
})

test('one stop has no way between stops to work out', () => {
  assert.equal(waitLines({ ...evening, stops: 1 })[2], 'Picking the one to go for')
})

test('the title follows the part of the day', () => {
  const title = (dayPart) => waitTitle({ ...evening, dayPart })
  assert.equal(title('morning'), 'Cooking up your morning')
  assert.equal(title('afternoon'), 'Cooking up your afternoon')
  assert.equal(title('evening'), 'Cooking up your evening')
  assert.equal(title('night'), 'Cooking up your night out')
})

test('the area is written as in the plan title', () => {
  assert.equal(firstLine('hsr layout'), 'Looking around Hsr Layout')
  assert.equal(firstLine('MG Road, Bengaluru'), 'Looking around MG Road')
  assert.equal(firstLine('St. John’s Wood'), 'Looking around St. John’s Wood')
  assert.equal(firstLine('東京駅'), 'Looking around 東京駅')
})

test('no numbers, and nothing too long to be a name', () => {
  assert.equal(firstLine('17.4156, 78.4347'), 'Looking around the area')
  assert.equal(firstLine('500034'), 'Looking around the area')
  assert.equal(firstLine(', Hyderabad'), 'Looking around the area')
  assert.equal(firstLine('Somewhere near the old clock tower'), 'Looking around the area')
})

test('a plan made from a card says which, and what is looked for first', () => {
  const books = { ...evening, card: cardOf('one_book_each') }
  assert.equal(waitTitle(books), 'Setting up One Book Each')
  const first = (area) => waitLines({ ...books, area })[0]
  assert.equal(first('Banjara Hills, Hyderabad'), 'Looking for a good bookshop near Banjara Hills')
  assert.equal(first('500034'), 'Looking for a good bookshop in the area')
  assert.equal(first(null), 'Looking for a good bookshop near you')
  // It has two stops at least, whatever the planner was last set to.
  assert.equal(waitLines({ ...books, stops: 1 })[2], 'Working out the way between stops')
  // The Blind Order goes to no special place.
  const blind = { ...evening, card: cardOf('blind_order') }
  assert.equal(waitLines(blind)[0], 'Looking around Banjara Hills')
})

test('a position with no name is where you are', () => {
  assert.equal(firstLine(null), 'Looking around you')
})

test('each line has time to be read, and a long wait is owned up to last', () => {
  const [second, third, late] = WAIT_STEPS_MS
  assert.ok(second >= 1500 && third - second >= 1500 && late > third)
})
