// The report a visitor sends about a shared quest or a creator page: the
// choices, what is sent and how it fails. Run with `npm test`.

import assert from 'node:assert/strict'
import test, { afterEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  REPORT_MESSAGE_MAX,
  REPORT_REASONS,
  cleanMessage,
  newReportId,
  reasonLabel,
  reportPayload,
  sendReport,
} = await loadSource('lib/report.ts')

const realFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = realFetch
})

const input = (overrides = {}) => ({
  reportId: '11111111-1111-4111-8111-111111111111',
  kind: 'quest',
  target: 'abc123',
  reason: 'spam',
  message: '',
  ...overrides,
})

test('the choices are the six reasons, in order, in the visitor\'s words', () => {
  assert.deepEqual(
    REPORT_REASONS.map((r) => r.id),
    ['hateful', 'sexual_or_violent', 'private_details', 'spam', 'impersonation', 'other'],
  )
  assert.deepEqual(
    REPORT_REASONS.map((r) => r.label),
    [
      'Hateful, rude or threatening',
      'Sexual or violent',
      "Someone's private details",
      'Spam or an advert',
      'Pretends to be someone else',
      'Something else',
    ],
  )
  assert.equal(reasonLabel('spam'), 'Spam or an advert')
  assert.equal(reasonLabel('odd'), 'odd')
})

test('the message is trimmed and cut to 500 characters', () => {
  assert.equal(REPORT_MESSAGE_MAX, 500)
  assert.equal(cleanMessage('  hello \n'), 'hello')
  assert.equal(cleanMessage('a'.repeat(900)).length, 500)
  assert.equal(cleanMessage('   '), '')
})

test('the body has exactly the five fields of the contract', () => {
  const body = reportPayload(input({ message: '  rude  ', kind: 'page', target: 'priya' }))
  assert.deepEqual(body, {
    report_id: '11111111-1111-4111-8111-111111111111',
    kind: 'page',
    target: 'priya',
    reason: 'spam',
    message: 'rude',
  })
})

test('a new report id looks like a uuid and differs each time', () => {
  const a = newReportId()
  assert.match(a, /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/)
  assert.notEqual(a, newReportId())
})

test('a 204 is sent, and the request is a JSON POST to /api/report', async () => {
  let seen
  globalThis.fetch = async (url, init) => {
    seen = { url, init }
    return new Response(null, { status: 204 })
  }
  assert.equal(await sendReport(input({ message: ' words ' }), 'https://api.test'), 'sent')
  assert.equal(seen.url, 'https://api.test/api/report')
  assert.equal(seen.init.method, 'POST')
  assert.equal(seen.init.headers['Content-Type'], 'application/json')
  assert.equal(JSON.parse(seen.init.body).message, 'words')
})

test('413, 422, 503 and a lost connection all fail, without throwing', async () => {
  for (const status of [413, 422, 503]) {
    globalThis.fetch = async () => new Response('{}', { status })
    assert.equal(await sendReport(input(), 'https://api.test'), 'failed')
  }
  globalThis.fetch = async () => {
    throw new TypeError('Failed to fetch')
  }
  assert.equal(await sendReport(input(), 'https://api.test'), 'failed')
})

test('a retry sends the same report id', async () => {
  const ids = []
  globalThis.fetch = async (_url, init) => {
    ids.push(JSON.parse(init.body).report_id)
    return ids.length === 1
      ? new Response('{}', { status: 503 })
      : new Response(null, { status: 204 })
  }
  assert.equal(await sendReport(input(), 'https://api.test'), 'failed')
  assert.equal(await sendReport(input(), 'https://api.test'), 'sent')
  assert.equal(ids[0], ids[1])
})
