// What a browser remembers about votes. Run with `npm test`.

import assert from 'node:assert/strict'
import { webcrypto } from 'node:crypto'
import test, { beforeEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const { keepName, keepSecret, keptPlans, lastName, newSecret, secretFor } =
  await loadSource('lib/voteStore.ts')

let kept
beforeEach(() => {
  kept = new Map()
  globalThis.window = {
    crypto: webcrypto,
    localStorage: {
      getItem: (key) => kept.get(key) ?? null,
      setItem: (key, value) => kept.set(key, String(value)),
      removeItem: (key) => kept.delete(key),
      key: (index) => [...kept.keys()][index] ?? null,
      get length() {
        return kept.size
      },
    },
  }
})

/** A browser that keeps nothing, and says so by throwing. */
function noStorage() {
  globalThis.window = {
    crypto: webcrypto,
    get localStorage() {
      throw new Error('SecurityError')
    },
  }
}

test('every vote gets a secret of its own, in the form the server takes', () => {
  const secrets = Array.from({ length: 50 }, newSecret)
  assert.equal(new Set(secrets).size, 50)
  // backend/vote_routes.py, _SECRET_RE.
  for (const secret of secrets) assert.match(secret, /^[A-Za-z0-9_-]{22,64}$/)
})

test('a secret is known again for its own vote, and only for that one', () => {
  assert.equal(secretFor('abcd2345'), null)
  keepSecret('abcd2345', 'mine')
  assert.equal(secretFor('abcd2345'), 'mine')
  assert.equal(secretFor('wxyz6789'), null)
  // Another tab of the same browser voted meanwhile.
  kept.set('moodyeat:vote_wxyz6789', 'theirs')
  assert.equal(secretFor('wxyz6789'), 'theirs')
})

test('with no storage the vote can still be moved until the page is closed', () => {
  noStorage()
  assert.equal(secretFor('nost2345'), null)
  keepSecret('nost2345', 'held')
  assert.equal(secretFor('nost2345'), 'held')
  keepName('Meera')
  assert.equal(lastName(), '')
  assert.deepEqual(keptPlans(), [])
})

test('the last name is there to start with, and an empty one takes it away', () => {
  assert.equal(lastName(), '')
  keepName('Meera')
  assert.equal(lastName(), 'Meera')
  keepName('')
  assert.equal(lastName(), '')
  assert.equal(kept.size, 0)
})

test('only plans are read out of what the browser keeps', () => {
  kept.set('quest_a', '{"id":"a"}')
  kept.set('moodyeat:vote_abcd2345', 'mine')
  kept.set('quest_b', '{broken')
  kept.set('savedQuests', '[{"id":"c"}]')
  kept.set('quest_d', '{"id":"d"}')
  assert.deepEqual(keptPlans().map((plan) => plan.id), ['a', 'd'])
})
