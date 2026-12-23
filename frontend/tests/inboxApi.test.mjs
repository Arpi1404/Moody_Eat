// How the inbox page's server calls fail, and how it reads what comes back.
// Run with `npm test`.

import assert from 'node:assert/strict'
import test, { afterEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  InboxError,
  failureFrom,
  inboxRequest,
  isDeadKey,
  parseEntry,
  parseInbox,
  parseReport,
} =
  await loadSource('lib/inboxApi.ts')

const realFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = realFetch
})

test('a refused key is dead, and so is one refused too often', () => {
  const refused = failureFrom(401, { detail: { code: 'bad_key' } })
  const tooOften = failureFrom(429, { detail: { code: 'too_many' } })
  assert.equal(refused.reason, 'bad_key')
  assert.equal(tooOften.reason, 'too_many')
  assert.ok(isDeadKey(refused) && isDeadKey(tooOften))
  assert.match(refused.message, /doesn't work/)
  assert.match(tooOften.message, /Wait a few minutes/)
})

test('the ceiling on requests says nothing about the key', () => {
  const busy = failureFrom(429, { detail: 'Rate limit exceeded. Try again later.' })
  assert.equal(busy.reason, 'busy')
  assert.match(busy.message, /Wait a minute/)
  assert.equal(isDeadKey(busy), false)
  assert.equal(failureFrom(429, null).reason, 'busy')
})

test('anything else is "unavailable", and never a dead key', () => {
  for (const status of [400, 404, 422, 500, 503]) {
    const err = failureFrom(status, { detail: { code: 'bad_key' } })
    assert.equal(err.reason, 'unavailable', String(status))
    assert.equal(isDeadKey(err), false)
  }
  assert.equal(isDeadKey(new Error('offline')), false)
  assert.equal(isDeadKey(null), false)
})

test('every failure has a plain message', () => {
  for (const reason of ['bad_key', 'too_many', 'busy', 'unavailable']) {
    const { message } = new InboxError(reason)
    assert.ok(message.length > 10)
    assert.doesNotMatch(message, /—/)
  }
})

test('a request sends the key as a bearer header and never caches', async () => {
  let seen
  globalThis.fetch = async (url, init) => {
    seen = { url, init }
    return new Response('{}', { status: 200 })
  }
  await inboxRequest('https://api.test', '/api/feedback/inbox', 'secret', 'GET')
  assert.equal(seen.url, 'https://api.test/api/feedback/inbox')
  assert.equal(seen.init.headers.Authorization, 'Bearer secret')
  assert.equal(seen.init.method, 'GET')
  assert.equal(seen.init.cache, 'no-store')
  assert.ok(seen.init.signal)
})

test('a 401 is a dead key, a 500 or a lost connection is not', async () => {
  const ask = () => inboxRequest('https://api.test', '/x', 'k', 'GET')
  globalThis.fetch = async () => new Response('{}', { status: 401 })
  await assert.rejects(ask, (err) => err.reason === 'bad_key')
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: { code: 'too_many' } }), { status: 429 })
  await assert.rejects(ask, (err) => err.reason === 'too_many')
  globalThis.fetch = async () => new Response('oops', { status: 500 })
  await assert.rejects(ask, (err) => err.reason === 'unavailable')
  globalThis.fetch = async () => {
    throw new TypeError('Failed to fetch')
  }
  await assert.rejects(ask, (err) => err.reason === 'unavailable')
})

test('a request that gets no answer is abandoned', async () => {
  globalThis.fetch = (_url, init) =>
    new Promise((_resolve, reject) => {
      init.signal.addEventListener('abort', () => reject(new DOMException('x', 'AbortError')))
    })
  const realSetTimeout = globalThis.setTimeout
  globalThis.setTimeout = (fn) => realSetTimeout(fn, 0)
  try {
    await assert.rejects(
      () => inboxRequest('https://api.test', '/x', 'k', 'GET'),
      (err) => err.reason === 'unavailable',
    )
  } finally {
    globalThis.setTimeout = realSetTimeout
  }
})

test('an entry with missing fields is read, not rejected', () => {
  const entry = parseEntry({ feedback_id: 'a', rating: 4 })
  assert.deepEqual(entry, {
    feedbackId: 'a',
    createdAt: '',
    updatedAt: '',
    rating: 4,
    message: '',
    questId: null,
    occasion: null,
    budget: null,
    questOrigin: null,
    questTitle: null,
    visited: false,
    places: [],
  })
})

test('an entry that cannot be shown is left out', () => {
  for (const raw of [null, 5, 'x', {}, { feedback_id: 'a' }, { feedback_id: 'a', rating: 0 },
    { feedback_id: 'a', rating: 6 }, { feedback_id: 'a', rating: '4' }, { feedback_id: 'a', rating: 4.5 },
    { rating: 4 }]) {
    assert.equal(parseEntry(raw), null, JSON.stringify(raw))
  }
})

test('places are read defensively', () => {
  const entry = parseEntry({
    feedback_id: 'a',
    rating: 2,
    places: [{ place_id: 'p1', name: 'Truffles' }, { place_id: 'p2' }, {}, null, 'x', { place_id: 'p3', name: 7 }],
  })
  assert.deepEqual(entry.places, [
    { placeId: 'p1', name: 'Truffles' },
    { placeId: 'p2', name: null },
    { placeId: 'p3', name: null },
  ])
  assert.deepEqual(parseEntry({ feedback_id: 'a', rating: 2, places: 'nope' }).places, [])
})

test('an inbox with odd content still opens', () => {
  assert.deepEqual(parseInbox(null), { entries: [], more: false, reports: [], reportsMore: false })
  assert.deepEqual(parseInbox({ entries: 'x' }), { entries: [], more: false, reports: [], reportsMore: false })
  const inbox = parseInbox({
    more: true,
    entries: [{ feedback_id: 'a', rating: 5 }, { nope: 1 }, { feedback_id: 'b', rating: 1 }],
  })
  assert.equal(inbox.more, true)
  assert.deepEqual(inbox.entries.map((e) => e.feedbackId), ['a', 'b'])
  assert.equal(parseInbox({ more: 'yes' }).more, false)
})

test('visited is true only for a real true, and a missing field is false', () => {
  const visited = (extra) => parseEntry({ feedback_id: 'a', rating: 4, ...extra }).visited
  assert.equal(visited({ visited: true }), true)
  assert.equal(visited({}), false)
  for (const odd of [false, 'true', 1, null, [], {}]) assert.equal(visited({ visited: odd }), false)
})

test('reports are read defensively, and a missing list is empty', () => {
  const good = {
    report_id: 'r1',
    kind: 'quest',
    target: 'abc123',
    reason: 'spam',
    message: 'an advert',
    created_at: '2026-12-20T10:00:00',
    taken_down_at: null,
    target_exists: true,
  }
  assert.deepEqual(parseReport(good), {
    reportId: 'r1',
    kind: 'quest',
    target: 'abc123',
    reason: 'spam',
    message: 'an advert',
    createdAt: '2026-12-20T10:00:00',
    takenDownAt: null,
    targetExists: true,
  })
  assert.equal(parseReport({ ...good, kind: 'user' }), null)
  assert.equal(parseReport({ ...good, target: '' }), null)
  assert.equal(parseReport(null), null)
  assert.equal(parseReport({ ...good, target_exists: false }).targetExists, false)
  assert.equal(parseReport({ ...good, taken_down_at: 'now' }).takenDownAt, 'now')
  const inbox = parseInbox({ reports: [good, { nope: 1 }], reports_more: true })
  assert.equal(inbox.reports.length, 1)
  assert.equal(inbox.reportsMore, true)
  assert.deepEqual(parseInbox({}).reports, [])
})
