// What the page does with each answer about a vote. Run with `npm test`.

import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { castVote, endVote, fetchVote, refreshVote, startVote } = await loadSource('lib/voteApi.ts')

const TAP_AGAIN = "That didn't go through. Tap again."

/** `answer`: what the server says, or an Error for no answer. */
function server(answer) {
  const asked = []
  globalThis.fetch = async (url, init) => {
    asked.push({ path: new URL(url).pathname + new URL(url).search, ...init })
    if (answer instanceof Error) throw answer
    return answer
  }
  return asked
}

const says = (status, body) => new Response(JSON.stringify(body), { status })
const refuses = (status, code, message) => says(status, { detail: { code, message } })

test('the secret goes in a header, never in the address', async () => {
  const asks = [
    [() => fetchVote('abcd2345', 'shh'), '/api/vote/abcd2345', 'GET', undefined],
    [() => refreshVote('abcd2345', 'shh'), '/api/vote/abcd2345?plans=0', 'GET', undefined],
    [() => castVote('abcd2345', 'shh', 1), '/api/vote/abcd2345/ballot', 'POST', { choice: 1 }],
    [
      () => castVote('abcd2345', 'shh', 1, ''),
      '/api/vote/abcd2345/ballot',
      'POST',
      { choice: 1, name: '' },
    ],
    [() => endVote('abcd2345', 'shh', 2), '/api/vote/abcd2345/close', 'POST', { choice: 2 }],
  ]
  for (const [ask, path, method, body] of asks) {
    const asked = server(says(200, { code: 'abcd2345' }))
    assert.deepEqual(await ask(), { code: 'abcd2345' })
    assert.equal(asked.length, 1)
    assert.equal(asked[0].path, path)
    assert.equal(asked[0].method, method)
    assert.equal(asked[0].headers.Authorization, 'Bearer shh')
    assert.deepEqual(asked[0].body && JSON.parse(asked[0].body), body)
  }
  // Nobody has voted here yet: nothing to say who it is.
  const asked = server(says(200, {}))
  await fetchVote('abcd2345', null)
  assert.equal('Authorization' in asked[0].headers, false)
})

test('a new vote gives back its code', async () => {
  const asked = server(says(200, { code: 'abcd2345', path: '/v/abcd2345' }))
  const closes = new Date('2026-12-25T11:00:00Z')
  assert.equal(await startVote([{ id: 'a' }, { id: 'b' }], closes, 'shh'), 'abcd2345')
  assert.equal(asked[0].path, '/api/vote')
  assert.deepEqual(JSON.parse(asked[0].body), {
    quests: [{ id: 'a' }, { id: 'b' }],
    closes_at: '2026-12-25T11:00:00.000Z',
  })
})

test('every other answer has a reason the page knows, and words of ours', async () => {
  const halfway = {
    ok: true,
    status: 200,
    json: async () => {
      throw new TypeError('Load failed')
    },
  }
  const answers = [
    [new TypeError('Failed to fetch'), 'unreachable', TAP_AGAIN],
    [halfway, 'unreachable', TAP_AGAIN],
    // Something in between answers with a page of its own.
    [new Response('<html>', { status: 502 }), 'unreachable', TAP_AGAIN],
    [says(429, { detail: 'Too many requests' }), 'unreachable', /a lot of taps/],
    [refuses(503, 'vote_busy', 'Lots of votes came in at once.'), 'unreachable', /^Lots of votes/],
    [says(500, { detail: 'Internal Server Error' }), 'unreachable', TAP_AGAIN],
    [refuses(409, 'vote_closed', 'This vote has closed.'), 'closed', 'This vote has closed.'],
    [refuses(409, 'vote_full', 'This vote is full.'), 'refused', 'This vote is full.'],
    [refuses(422, 'bad_name', 'Just a name, please.'), 'refused', 'Just a name, please.'],
    [refuses(404, 'vote_not_found', "This vote isn't here any more."), 'missing', /./],
    // A server from before votes, and an address that is no code.
    [says(404, { detail: 'Not Found' }), 'missing', /./],
    [says(422, { detail: [{ loc: ['path', 'code'], msg: 'no' }] }), 'missing', /./],
  ]
  for (const [answer, reason, message] of answers) {
    server(answer)
    await assert.rejects(castVote('abcd2345', 'shh', 0), (error) => {
      assert.equal(error.reason, reason)
      if (typeof message === 'string') assert.equal(error.message, message)
      else assert.match(error.message, message)
      return true
    })
  }
})
