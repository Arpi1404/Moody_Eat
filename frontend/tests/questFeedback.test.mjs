// Quest feedback: what is sent, what is remembered, and the one-at-a-time
// sender. Run with `npm test`.

import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  FEEDBACK_MESSAGE_MAX,
  RATING_LABELS,
  createFeedbackSender,
  feedbackPayload,
  messageLabel,
  readStoredFeedback,
  sendVisitFeedback,
  visitFeedbackPayload,
  writeStoredFeedback,
} = await loadSource('lib/questFeedback.ts')
const { RATING_FACES } = await loadSource('lib/ratingFaces.ts')

const ID = '22222222-2222-4222-8222-222222222222'
const PLACE = (n) => `ChIJ-place-id-number-${n}`

function quest(overrides = {}) {
  return {
    id: '11111111-1111-4111-8111-111111111111',
    title: 'Priya’s anniversary in Indiranagar',
    occasion: 'date',
    total_cost_estimate: 'mid',
    origin: 'generated',
    created_by: 'Priya',
    narrative: 'A private note about us',
    stops: [1, 2, 3].map((n) => ({
      place: {
        provider_id: PLACE(n),
        name: `Secret Place ${n}`,
        lat: 12.97,
        lng: 77.59,
      },
      note: 'ask for the corner table',
    })),
    ...overrides,
  }
}

function fakeStorage(initial = {}) {
  const data = new Map(Object.entries(initial))
  return {
    data,
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => void data.set(key, String(value)),
  }
}

test('five faces, five labels, and a prompt that fits the rating', () => {
  assert.equal(RATING_FACES.length, 5)
  assert.deepEqual([...RATING_LABELS], ['Bad', 'Not great', 'Okay', 'Good', 'Great'])
  for (const rating of [1, 2, 3]) assert.equal(messageLabel(rating), 'What was off?')
  for (const rating of [4, 5]) assert.equal(messageLabel(rating), 'What did you like?')
  assert.equal(FEEDBACK_MESSAGE_MAX, 500)
})

test('the payload has the rating, the context and the place ids in order', () => {
  const body = feedbackPayload(quest(), { feedbackId: ID, rating: 4, message: 'Lovely' })
  assert.deepEqual(body, {
    feedback_id: ID,
    rating: 4,
    message: 'Lovely',
    quest_id: '11111111-1111-4111-8111-111111111111',
    occasion: 'date',
    budget: 'mid',
    quest_origin: 'generated',
    place_ids: [PLACE(1), PLACE(2), PLACE(3)],
  })
})

test('the payload carries nothing private', () => {
  const text = JSON.stringify(
    feedbackPayload(quest(), { feedbackId: ID, rating: 2, message: '' }),
  )
  for (const secret of ['Priya', 'Indiranagar', 'Secret Place', 'corner table', '12.97', '77.59', 'private note', 'created_by', 'title', 'lat', 'lng']) {
    assert.ok(!text.includes(secret), `${secret} must not be sent`)
  }
})

test('an origin that is missing is sent as null', () => {
  const body = feedbackPayload(quest({ origin: undefined }), { feedbackId: ID, rating: 3, message: '' })
  assert.equal(body.quest_origin, null)
})

test('place ids the server would refuse are dropped, not sent', () => {
  const odd = quest()
  odd.stops[0].place.provider_id = undefined
  odd.stops[1].place.provider_id = 'short'
  odd.stops[2].place.provider_id = 'has spaces in it!'
  odd.stops.push({ place: {} }, { place: { provider_id: PLACE(9) } })
  const body = feedbackPayload(odd, { feedbackId: ID, rating: 5, message: '' })
  assert.deepEqual(body.place_ids, [PLACE(9)])
})

test('at most ten place ids are sent, the first ten', () => {
  const long = quest({
    stops: Array.from({ length: 13 }, (_, n) => ({ place: { provider_id: PLACE(n) } })),
  })
  const body = feedbackPayload(long, { feedbackId: ID, rating: 5, message: '' })
  assert.deepEqual(body.place_ids, Array.from({ length: 10 }, (_, n) => PLACE(n)))
})

test('stored feedback round-trips', () => {
  globalThis.localStorage = fakeStorage()
  writeStoredFeedback('q1', { feedbackId: ID, rating: 5, message: 'Great' })
  assert.deepEqual(readStoredFeedback('q1'), { feedbackId: ID, rating: 5, message: 'Great' })
  assert.equal(readStoredFeedback('other'), null)
})

test('junk in storage reads as nothing', () => {
  const key = (id) => `moodyeat:quest_feedback_${id}`
  const bad = [
    'not json',
    'null',
    '42',
    '"text"',
    '[]',
    '{}',
    JSON.stringify({ feedbackId: ID, rating: 0, message: '' }),
    JSON.stringify({ feedbackId: ID, rating: 6, message: '' }),
    JSON.stringify({ feedbackId: ID, rating: 4.5, message: '' }),
    JSON.stringify({ feedbackId: ID, rating: '4', message: '' }),
    JSON.stringify({ feedbackId: ID, rating: 4 }),
    JSON.stringify({ feedbackId: ID, rating: 4, message: 7 }),
    JSON.stringify({ feedbackId: ID, rating: 4, message: 'x'.repeat(501) }),
    JSON.stringify({ feedbackId: 'nope', rating: 4, message: '' }),
    JSON.stringify({ rating: 4, message: '' }),
  ]
  globalThis.localStorage = fakeStorage(
    Object.fromEntries(bad.map((value, n) => [key(`bad${n}`), value])),
  )
  bad.forEach((_, n) => assert.equal(readStoredFeedback(`bad${n}`), null))
})

test('the old thumbs votes are ignored', () => {
  globalThis.localStorage = fakeStorage({ 'moodyeat:feedback_q1': 'up' })
  assert.equal(readStoredFeedback('q1'), null)
})

test('a localStorage that throws neither reads nor writes loudly', () => {
  const throwing = () => {
    throw new Error('blocked')
  }
  globalThis.localStorage = { getItem: throwing, setItem: throwing }
  assert.equal(readStoredFeedback('q1'), null)
  assert.doesNotThrow(() =>
    writeStoredFeedback('q1', { feedbackId: ID, rating: 3, message: '' }),
  )
})

// ── The sender ──────────────────────────────────────────────────────────────

/** A send whose requests wait until the test settles them. */
function harness(initial = null) {
  const calls = []
  const confirmed = []
  const sender = createFeedbackSender({
    initial,
    send: (state) =>
      new Promise((resolve, reject) => {
        calls.push({ state, resolve, reject })
      }),
    onConfirmed: (state, previous) => confirmed.push({ state, previous }),
  })
  return { sender, calls, confirmed }
}

const tick = () => new Promise((resolve) => setImmediate(resolve))

test('a tap sends the rating at once and is confirmed when the server says so', async () => {
  const { sender, calls, confirmed } = harness()
  sender.setRating(4)
  assert.deepEqual(calls.map((c) => c.state), [{ rating: 4, message: '' }])
  assert.equal(sender.getSnapshot().phase, 'saving')
  assert.equal(sender.getSnapshot().confirmed, null)
  assert.equal(sender.getSnapshot().rating, 4)

  calls[0].resolve()
  await tick()
  const snap = sender.getSnapshot()
  assert.equal(snap.phase, 'idle')
  assert.deepEqual(snap.confirmed, { rating: 4, message: '' })
  assert.equal(snap.confirmedKind, 'rating')
  assert.deepEqual(confirmed, [{ state: { rating: 4, message: '' }, previous: null }])
})

test('only one request is out at a time and the latest state is sent after', async () => {
  const { sender, calls } = harness()
  for (const rating of [1, 2, 3, 4, 5]) sender.setRating(rating)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].state.rating, 1)

  calls[0].resolve()
  await tick()
  assert.equal(calls.length, 2)
  assert.equal(calls[1].state.rating, 5)

  calls[1].resolve()
  await tick()
  assert.equal(calls.length, 2)
  assert.deepEqual(sender.getSnapshot().confirmed, { rating: 5, message: '' })
})

test('tapping back while a request is out sends one more request for the latest', async () => {
  const { sender, calls } = harness({ rating: 3, message: '' })
  sender.setRating(4)
  sender.setRating(3)
  calls[0].resolve()
  await tick()
  // 4 was confirmed, then 3 is wanted again: one more request, for 3.
  assert.deepEqual(calls.map((c) => c.state.rating), [4, 3])
  calls[1].resolve()
  await tick()
  assert.equal(sender.getSnapshot().confirmed.rating, 3)
})

test('a failure is reported, and Try again resends the same state', async () => {
  const { sender, calls, confirmed } = harness()
  sender.setRating(2)
  calls[0].reject(new Error('offline'))
  await tick()
  assert.equal(sender.getSnapshot().phase, 'failed')
  assert.equal(sender.getSnapshot().confirmed, null)
  assert.equal(confirmed.length, 0)

  sender.retry()
  assert.equal(calls.length, 2)
  assert.deepEqual(calls[1].state, { rating: 2, message: '' })
  calls[1].resolve()
  await tick()
  assert.equal(sender.getSnapshot().phase, 'idle')
  assert.equal(sender.getSnapshot().confirmed.rating, 2)
})

test('a newer tap replaces a request that failed', async () => {
  const { sender, calls } = harness()
  sender.setRating(2)
  sender.setRating(5)
  calls[0].reject(new Error('offline'))
  await tick()
  assert.equal(sender.getSnapshot().phase, 'saving')
  assert.equal(calls[1].state.rating, 5)
  calls[1].resolve()
  await tick()
  assert.equal(sender.getSnapshot().confirmed.rating, 5)
})

test('Try again does nothing unless something failed', async () => {
  const { sender, calls } = harness()
  sender.retry()
  sender.setRating(3)
  sender.retry()
  assert.equal(calls.length, 1)
})

test('a message goes out only when Send is pressed, and with the rating', async () => {
  const { sender, calls, confirmed } = harness()
  sender.setRating(2)
  calls[0].resolve()
  await tick()
  // The sender never sees a draft, so there is nothing to send until Send.
  assert.equal(calls.length, 1)

  sender.sendMessage('Too far between stops')
  assert.deepEqual(calls[1].state, { rating: 2, message: 'Too far between stops' })
  calls[1].resolve()
  await tick()
  assert.equal(sender.getSnapshot().confirmedKind, 'message')
  assert.equal(confirmed[1].previous.message, '')
})

test('changing the rating resends the confirmed message, never a draft', async () => {
  const { sender, calls } = harness({ rating: 2, message: 'Too far' })
  // Typing happens in the component; the sender is only told about Send.
  sender.setRating(4)
  assert.deepEqual(calls[0].state, { rating: 4, message: 'Too far' })
  calls[0].resolve()
  await tick()
  sender.setRating(5)
  assert.deepEqual(calls[1].state, { rating: 5, message: 'Too far' })
})

test('a message sent while a rating is out is not lost, and nothing is overwritten', async () => {
  const { sender, calls } = harness()
  sender.setRating(4)
  sender.sendMessage('Loved the pasta')
  sender.setRating(5)
  calls[0].resolve()
  await tick()
  assert.equal(calls.length, 2)
  assert.deepEqual(calls[1].state, { rating: 5, message: 'Loved the pasta' })
  calls[1].resolve()
  await tick()
  assert.deepEqual(sender.getSnapshot().confirmed, { rating: 5, message: 'Loved the pasta' })
})

test('a retry after a failed Send includes the message', async () => {
  const { sender, calls } = harness({ rating: 3, message: '' })
  sender.sendMessage('The queue was long')
  calls[0].reject(new Error('offline'))
  await tick()
  assert.equal(sender.getSnapshot().phase, 'failed')
  assert.equal(sender.getSnapshot().confirmed.message, '')

  sender.retry()
  assert.deepEqual(calls[1].state, { rating: 3, message: 'The queue was long' })
})

test('a saved message can be cleared', async () => {
  const { sender, calls } = harness({ rating: 3, message: 'Meh' })
  sender.sendMessage('')
  assert.deepEqual(calls[0].state, { rating: 3, message: '' })
})

test('a message cannot be sent before a rating', () => {
  const { sender, calls } = harness()
  sender.sendMessage('hello')
  assert.equal(calls.length, 0)
})

test('listeners hear about changes and can stop listening', async () => {
  const { sender, calls } = harness()
  let heard = 0
  const stop = sender.subscribe(() => heard++)
  sender.setRating(4)
  assert.ok(heard > 0)
  stop()
  const before = heard
  calls[0].resolve()
  await tick()
  assert.equal(heard, before)
  // The confirmation still happened with nobody listening.
  assert.equal(sender.getSnapshot().confirmed.rating, 4)
})

test('a card that was saved earlier starts confirmed', () => {
  const rated = harness({ rating: 5, message: '' }).sender.getSnapshot()
  assert.equal(rated.confirmedKind, 'rating')
  assert.equal(rated.rating, 5)
  const written = harness({ rating: 2, message: 'Words' }).sender.getSnapshot()
  assert.equal(written.confirmedKind, 'message')
})

test('after a lost answer, going back to the old rating is sent, not assumed', async () => {
  const { sender, calls } = harness({ rating: 4, message: '' })
  sender.setRating(2)
  // The server may have kept the 2 even though no answer came back.
  calls[0].reject(new Error('timed out'))
  await tick()
  sender.setRating(4)
  assert.deepEqual(calls.map((c) => c.state.rating), [2, 4])
  calls[1].resolve()
  await tick()
  assert.equal(sender.getSnapshot().phase, 'idle')
  assert.equal(sender.getSnapshot().confirmed.rating, 4)
  // Sure again: the same face once more is not another request.
  sender.setRating(4)
  assert.equal(calls.length, 2)
})

test('taking a message back is thanked as a rating, not as a message', async () => {
  const { sender, calls } = harness({ rating: 2, message: 'Too far apart' })
  sender.sendMessage('')
  assert.deepEqual(calls[0].state, { rating: 2, message: '' })
  calls[0].resolve()
  await tick()
  assert.equal(sender.getSnapshot().confirmedKind, 'rating')
})

// ── Rating sent from the journal after an outing ──

const VISIT_ID = '33333333-3333-4333-8333-333333333333'

test('the visit payload is the card payload, marked visited, with the note as the message', () => {
  const payload = visitFeedbackPayload(quest(), { feedbackId: VISIT_ID, rating: 5, note: ' Loved the tiramisu ' })
  assert.equal(payload.visited, true)
  assert.equal(payload.feedback_id, VISIT_ID)
  assert.equal(payload.rating, 5)
  assert.equal(payload.message, 'Loved the tiramisu')
  assert.equal(payload.quest_id, quest().id)
  assert.deepEqual(payload.place_ids, [PLACE(1), PLACE(2), PLACE(3)])
  const card = feedbackPayload(quest(), { feedbackId: ID, rating: 5, message: 'x' })
  assert.equal(card.visited, undefined)
})

test('the visit payload has its own id and carries no photos, title or names', () => {
  const stored = fakeStorage()
  globalThis.localStorage = stored
  writeStoredFeedback(quest().id, { feedbackId: ID, rating: 2, message: 'card' })
  const before = stored.getItem(`moodyeat:quest_feedback_${quest().id}`)
  const payload = visitFeedbackPayload(quest(), { feedbackId: VISIT_ID, rating: 4, note: 'ok' })
  assert.notEqual(payload.feedback_id, ID)
  // The card's remembered state is untouched.
  assert.equal(stored.getItem(`moodyeat:quest_feedback_${quest().id}`), before)
  assert.deepEqual(readStoredFeedback(quest().id), { feedbackId: ID, rating: 2, message: 'card' })
  delete globalThis.localStorage
  const text = JSON.stringify(payload)
  for (const word of ['Priya', 'Indiranagar', 'Secret Place', 'photos', 'data:image', 'corner table', 'private note', 'title']) {
    assert.ok(!text.includes(word), word)
  }
  assert.deepEqual(Object.keys(payload).sort(), [
    'budget', 'feedback_id', 'message', 'occasion', 'place_ids',
    'quest_id', 'quest_origin', 'rating', 'visited',
  ])
})

test('odd place ids are left out of the visit payload and a long note is cut', () => {
  const odd = quest({
    stops: [PLACE(1), 'short', 'has space in it!!', undefined].map((id) => ({
      place: id === undefined ? undefined : { provider_id: id, name: 'x', lat: 0, lng: 0 },
    })),
  })
  const payload = visitFeedbackPayload(odd, { feedbackId: VISIT_ID, rating: 3, note: 'a'.repeat(900) })
  assert.deepEqual(payload.place_ids, [PLACE(1)])
  assert.equal(payload.message.length, FEEDBACK_MESSAGE_MAX)
})

function visitHarness() {
  const sends = []
  const statuses = []
  const run = () =>
    sendVisitFeedback({
      payload: { feedback_id: VISIT_ID, visited: true },
      send: (payload) =>
        new Promise((resolve, reject) => sends.push({ payload, resolve, reject })),
      report: (status) => statuses.push(status),
    })
  return { sends, statuses, run }
}

test('a visit is reported as sending, and confirmed only after the server answers', async () => {
  const { sends, statuses, run } = visitHarness()
  const done = run()
  await tick()
  assert.deepEqual(statuses.map((s) => s.kind), ['sending'])
  sends[0].resolve()
  await done
  assert.deepEqual(statuses.map((s) => s.kind), ['sending', 'confirmed'])
})

test('a failed visit is reported as failed, never confirmed', async () => {
  const { sends, statuses, run } = visitHarness()
  const done = run()
  sends[0].reject(new Error('feedback_503'))
  await done
  assert.deepEqual(statuses.map((s) => s.kind), ['sending', 'failed'])
})

test('trying again sends the same id, so it can never be a second entry', async () => {
  const { sends, statuses, run } = visitHarness()
  const first = run()
  sends[0].reject(new Error('network'))
  await first
  statuses[1].retry()
  await tick()
  assert.equal(sends.length, 2)
  assert.equal(sends[1].payload, sends[0].payload)
  assert.equal(sends[1].payload.feedback_id, VISIT_ID)
  assert.equal(statuses.at(-1).kind, 'sending')
  sends[1].resolve()
  await tick()
  assert.equal(statuses.at(-1).kind, 'confirmed')
})

test('a reporter that throws does not stop the request or the report', async () => {
  const sends = []
  const seen = []
  await Promise.all([
    sendVisitFeedback({
      payload: {},
      send: (p) => new Promise((resolve) => sends.push(resolve)),
      report: (status) => {
        seen.push(status.kind)
        throw new Error('page gone')
      },
    }),
    tick().then(() => sends[0]()),
  ])
  assert.deepEqual(seen, ['sending', 'confirmed'])
})
