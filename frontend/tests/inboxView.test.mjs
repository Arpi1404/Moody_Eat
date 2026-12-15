// What the inbox page works out from its entries. Run with `npm test`.

import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  FILTER_TEXT,
  averageText,
  contextLine,
  filterEntries,
  isVisited,
  placeLabel,
  placeUrl,
  questPreviewPath,
  summarizeEntries,
  summaryText,
  whenText,
  withoutEntry,
} = await loadSource('lib/inboxView.ts')

const entry = (id, rating, extra = {}) => ({
  feedbackId: id,
  createdAt: '2026-12-01T10:00:00+00:00',
  updatedAt: '2026-12-01T10:00:00+00:00',
  rating,
  message: '',
  questId: null,
  occasion: 'date',
  budget: 'splurge',
  questOrigin: 'curated',
  questTitle: null,
  visited: false,
  places: [],
  ...extra,
})

const entries = [
  entry('a', 5, { message: 'Lovely' }),
  entry('b', 2),
  entry('c', 1, { message: '  ' }),
  entry('d', 4, { message: 'Good' }),
]

test('the summary counts ratings, messages and the average', () => {
  const summary = summarizeEntries(entries)
  assert.equal(summary.total, 4)
  assert.equal(summary.average, 3)
  assert.deepEqual(summary.byRating, { 1: 1, 2: 1, 3: 0, 4: 1, 5: 1 })
  // Blank words are not a message.
  assert.equal(summary.withMessage, 2)
})

test('an empty summary has no average', () => {
  const summary = summarizeEntries([])
  assert.equal(summary.average, null)
  assert.equal(summary.total, 0)
  assert.equal(averageText(null), '')
})

test('the average reads to one decimal', () => {
  assert.equal(averageText(4.25), '4.3 out of 5')
  assert.equal(averageText(4.2), '4.2 out of 5')
  assert.equal(averageText(5), '5.0 out of 5')
  assert.equal(summarizeEntries([entry('a', 4), entry('b', 4), entry('c', 5)]).average, 4.33)
})

test('the low filter keeps ratings 1 and 2 only', () => {
  assert.deepEqual(filterEntries(entries, 'low').map((e) => e.feedbackId), ['b', 'c'])
  assert.equal(filterEntries(entries, 'all'), entries)
  assert.deepEqual(filterEntries([entry('x', 3), entry('y', 5)], 'low'), [])
})

test('after a delete the summary is worked out from what is left', () => {
  const left = withoutEntry(entries, 'c')
  assert.deepEqual(left.map((e) => e.feedbackId), ['a', 'b', 'd'])
  const summary = summarizeEntries(left)
  assert.equal(summary.total, 3)
  assert.equal(summary.average, 3.67)
  assert.equal(summary.byRating[1], 0)
  assert.equal(filterEntries(left, 'low').length, 1)
  // Deleting what is not there changes nothing.
  assert.equal(withoutEntry(entries, 'zzz').length, 4)
  // And the list it came from is not changed.
  assert.equal(entries.length, 4)
})

test('the context line says what the quest was', () => {
  assert.equal(contextLine(entry('a', 5)), 'Date · Splurge · Ready-made quest')
  assert.equal(
    contextLine(entry('a', 5, { occasion: 'friends', budget: 'cheap', questOrigin: 'generated' })),
    'Friends · Cheap · Built for them',
  )
  assert.equal(
    contextLine(entry('a', 5, { occasion: 'solo', budget: 'mid', questOrigin: 'custom' })),
    'Solo · Mid · Made by a visitor',
  )
})

test('the context line leaves out what is missing or unknown', () => {
  assert.equal(contextLine(entry('a', 5, { questOrigin: null })), 'Date · Splurge')
  assert.equal(
    contextLine(entry('a', 5, { occasion: 'brunch', budget: 'lavish', questOrigin: 'robot' })),
    '',
  )
  assert.equal(
    contextLine(entry('a', 5, { occasion: null, budget: null, questOrigin: 'curated' })),
    'Ready-made quest',
  )
})

test('places say their name, or which stop they are', () => {
  assert.equal(placeLabel('Truffles', 0), 'Truffles')
  assert.equal(placeLabel(null, 0), 'Stop 1')
  assert.equal(placeLabel(null, 2), 'Stop 3')
})

test('a place links to Google Maps by its id', () => {
  const url = new URL(placeUrl('ChIJ-3cMy7oWrjsRu8up6eYKXaI', 'Truffles & Co'))
  assert.equal(url.origin + url.pathname, 'https://www.google.com/maps/search/')
  assert.equal(url.searchParams.get('query_place_id'), 'ChIJ-3cMy7oWrjsRu8up6eYKXaI')
  assert.equal(url.searchParams.get('query'), 'Truffles & Co')
  const unnamed = new URL(placeUrl('ChIJ-3cMy7oWrjsRu8up6eYKXaI', null))
  assert.equal(unnamed.searchParams.get('query_place_id'), 'ChIJ-3cMy7oWrjsRu8up6eYKXaI')
  assert.ok(unnamed.searchParams.get('query'))
})

test('only a real quest id becomes a preview link', () => {
  const id = '11111111-1111-4111-8111-111111111111'
  assert.equal(questPreviewPath(id), `/quest/preview/${id}`)
  for (const bad of [null, '', 'abc', '../../x', `${id}/../x`, 'javascript:alert(1)']) {
    assert.equal(questPreviewPath(bad), null, String(bad))
  }
})

test("the time is read as a moment, shown in the reader's own timezone", () => {
  const shown = whenText('2026-12-01T10:00:00+00:00', 'en-GB')
  assert.match(shown, /Dec 2026/)
  // A time with no zone was written in UTC.
  assert.equal(whenText('2026-12-01T10:00:00', 'en-GB'), shown)
  assert.equal(whenText('2026-12-01T10:00:00Z', 'en-GB'), shown)
  // The same moment written for another offset is the same moment.
  assert.equal(whenText('2026-12-01T15:30:00+05:30', 'en-GB'), shown)
})

test('a time that cannot be read is blank', () => {
  for (const bad of ['', 'yesterday', 'T']) assert.equal(whenText(bad), '')
})

// ── After going ──

test('entries after going are counted, filtered and said in the summary', () => {
  const mixed = [
    entry('a', 5, { visited: true }),
    entry('b', 2),
    entry('c', 1, { visited: true }),
  ]
  assert.equal(summarizeEntries(mixed).visited, 2)
  assert.deepEqual(filterEntries(mixed, 'visited').map((e) => e.feedbackId), ['a', 'c'])
  assert.deepEqual(filterEntries(mixed, 'low').map((e) => e.feedbackId), ['b', 'c'])
  assert.equal(filterEntries(mixed, 'all').length, 3)
  assert.equal(
    summaryText(summarizeEntries(mixed)),
    '3 ratings, 0 with a message, 2 after going.',
  )
})

test('with none after going the summary does not mention it', () => {
  const summary = summarizeEntries([entry('a', 5, { message: 'Hi' })])
  assert.equal(summary.visited, 0)
  assert.equal(summaryText(summary), '1 rating, 1 with a message.')
  assert.equal(summaryText(summarizeEntries([])), '0 ratings, 0 with a message.')
})

test('an entry without the field is not after going', () => {
  const old = entry('a', 3)
  delete old.visited
  assert.equal(isVisited(old), false)
  assert.equal(summarizeEntries([old]).visited, 0)
  assert.deepEqual(filterEntries([old], 'visited'), [])
})

test('the third filter has its own heading and empty text', () => {
  assert.equal(FILTER_TEXT.visited.title, 'After going')
  assert.ok(FILTER_TEXT.visited.none)
  assert.notEqual(FILTER_TEXT.visited.none, FILTER_TEXT.low.none)
})
