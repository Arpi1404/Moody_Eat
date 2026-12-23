// What a page can show when a request to our server fails: plain words for a
// lost connection, and the server's own words untouched. Run with `npm test`.

import assert from 'node:assert/strict'
import test, { afterEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const api = await loadSource('api.ts')

const realFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = realFetch
})

const NO_ANSWER = "Couldn't reach MoodyEat. Check your connection and try again."
const quest = { id: 'q1', stops: [] }

const CALLS = {
  generateQuest: () =>
    api.generateQuest({ location: 'Soho', occasion: 'date', cost_estimate: 'mid', people: 2 }),
  storeQuestForShare: () => api.storeQuestForShare(quest),
  fetchStoredQuest: () => api.fetchStoredQuest('abc123'),
  fetchCuratedQuests: () => api.fetchCuratedQuests('hyderabad'),
  fetchCuratedQuest: () => api.fetchCuratedQuest('one'),
  fetchStopAlternatives: () => api.fetchStopAlternatives(quest, 0),
  fetchStopAdditions: () => api.fetchStopAdditions(quest, 0, 'coffee'),
  searchNearbyPlaces: () =>
    api.searchNearbyPlaces({ query: 'Soho', categories: ['cafe'], radius_meters: 3000, limit: 12 }),
  fetchPlaceBlurbs: () =>
    api.fetchPlaceBlurbs({ mood: 'cozy', budget: 'mid', people: 2, places: [] }),
}

/** What each call fails with while `fetch` does this. */
async function failures(fetchLike) {
  globalThis.fetch = fetchLike
  const errors = {}
  for (const [name, call] of Object.entries(CALLS)) {
    errors[name] = await call().then(
      () => assert.fail(`${name} did not fail`),
      (err) => err,
    )
  }
  return errors
}

/** A reply that starts to arrive and then fails with `reason`. */
const halfOf = (reason) => async () =>
  new Response(
    new ReadableStream({
      start: (body) => body.enqueue(new TextEncoder().encode('{"id":"q1",')),
      pull: (body) => body.error(reason),
    }),
  )

test('a lost connection never shows in the words of the browser', async () => {
  for (const words of [
    'Failed to fetch',
    'Load failed',
    'NetworkError when attempting to fetch resource.',
  ]) {
    const lost = new TypeError(words)
    for (const fetchLike of [() => Promise.reject(lost), halfOf(lost)]) {
      for (const [name, err] of Object.entries(await failures(fetchLike))) {
        assert.equal(err.message, NO_ANSWER, name)
        assert.equal(err.cause, lost, name)
      }
    }
  }
})

test('a cancelled request comes through unchanged', async () => {
  const cancelled = new DOMException('The operation was aborted.', 'AbortError')
  for (const fetchLike of [() => Promise.reject(cancelled), halfOf(cancelled)]) {
    for (const [name, err] of Object.entries(await failures(fetchLike))) {
      assert.equal(err, cancelled, name)
    }
  }
})

test('a cancelled location look-up is still an AbortError', async () => {
  globalThis.fetch = (_url, { signal }) =>
    new Promise((_resolve, reject) => {
      signal.addEventListener('abort', () => reject(signal.reason))
    })
  const typing = new AbortController()
  const asked = api.fetchLocationSuggestions('Ban', 'session', typing.signal)
  typing.abort()
  await assert.rejects(asked, { name: 'AbortError' })
})

test("the server's own words stay as they are", async () => {
  const reply = (status, body) => {
    globalThis.fetch = async () => new Response(JSON.stringify(body), { status })
  }
  const words = 'No places could be found there. Try a bigger area nearby.'
  for (const detail of [words, { message: words }]) {
    reply(422, { detail })
    for (const name of [
      'generateQuest',
      'fetchStopAlternatives',
      'fetchStopAdditions',
      'searchNearbyPlaces',
      'fetchPlaceBlurbs',
    ]) {
      await assert.rejects(CALLS[name], { message: words }, name)
    }
  }
  reply(404, { detail: { message: 'Shared quest not found.' } })
  await assert.rejects(CALLS.fetchStoredQuest, {
    message: 'This shared quest link does not exist — check for typos.',
    status: 404,
  })
  reply(429, { detail: 'Rate limit exceeded.', retry_after_seconds: 1500 })
  await assert.rejects(CALLS.generateQuest, /Try again in about 25 minutes/)
})

test('a reply that arrives whole is read as before', async () => {
  const reply = (body) => {
    globalThis.fetch = async () => new Response(JSON.stringify(body))
  }
  reply(quest)
  assert.deepEqual(await CALLS.generateQuest(), quest)
  assert.deepEqual(await CALLS.fetchStoredQuest(), quest)
  assert.deepEqual(await CALLS.fetchCuratedQuest(), quest)
  reply([quest])
  assert.deepEqual(await CALLS.fetchCuratedQuests(), [quest])
  reply([{ kind: 'coffee' }])
  assert.deepEqual(await CALLS.fetchStopAlternatives(), [{ kind: 'coffee' }])
  assert.deepEqual(await CALLS.fetchStopAdditions(), [{ kind: 'coffee' }])
  reply({ short_id: 'abc123' })
  assert.equal(await CALLS.storeQuestForShare(), 'abc123')
  reply({ places: [], count: 0 })
  assert.deepEqual(await CALLS.searchNearbyPlaces(), { places: [], count: 0 })
  reply({ blurbs: { p1: 'Good coffee.' } })
  assert.deepEqual(await CALLS.fetchPlaceBlurbs(), { p1: 'Good coffee.' })
})
