// The key store behind the private links (creator pages and the feedback
// inbox): where a key is kept, and that each page keeps it under its own
// names. Run with `npm test`.

import assert from 'node:assert/strict'
import test, { beforeEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const { createKeyStore } = await loadSource('lib/privateKey.ts')
const creator = await loadSource('lib/creatorKey.ts')
const inbox = await loadSource('lib/inboxKey.ts')

let storage
let address
let replaced

function install({ broken = false } = {}) {
  storage = new Map()
  replaced = []
  address = { hash: '', pathname: '/inbox' }
  globalThis.localStorage = {
    getItem: (name) => {
      if (broken) throw new Error('blocked')
      return storage.get(name) ?? null
    },
    setItem: (name, value) => {
      if (broken) throw new Error('blocked')
      storage.set(name, value)
    },
    removeItem: (name) => {
      if (broken) throw new Error('blocked')
      storage.delete(name)
    },
  }
  globalThis.window = {
    location: address,
    history: {
      state: null,
      replaceState: (...args) => replaced.push(args),
    },
  }
}

beforeEach(() => install())

const names = { key: 'k', freshKey: 'k_new', windowName: '__k' }

test('a key taken from the address is kept apart until the server accepts it', () => {
  const store = createKeyStore(names)
  address.hash = '#k=abc_DEF-123'
  assert.equal(store.captureKeyFromAddress(), true)
  assert.equal(storage.get('k_new'), 'abc_DEF-123')
  assert.equal(store.newKey(), 'abc_DEF-123')
  assert.equal(store.storedKey(), null)
  // The address bar is cleaned: path only, no hash.
  assert.deepEqual(replaced, [[null, '', '/inbox']])
  store.keepKey('abc_DEF-123')
  assert.equal(store.storedKey(), 'abc_DEF-123')
  assert.equal(store.newKey(), null)
})

test('an address with no key changes nothing', () => {
  const store = createKeyStore(names)
  for (const hash of ['', '#', '#k=', '#other=1', '#x#k=abc']) {
    address.hash = hash
    assert.equal(store.captureKeyFromAddress(), false, hash)
  }
  assert.equal(storage.size, 0)
  assert.equal(replaced.length, 0)
})

test('a key stops at the first "&"', () => {
  const store = createKeyStore(names)
  address.hash = '#k=abc&utm=1'
  store.captureKeyFromAddress()
  assert.equal(store.newKey(), 'abc')
})

test('a dead fresh key can be dropped without touching the stored one', () => {
  const store = createKeyStore(names)
  store.keepKey('old')
  address.hash = '#k=new'
  store.captureKeyFromAddress()
  store.dropNewKey()
  assert.equal(store.newKey(), null)
  assert.equal(store.storedKey(), 'old')
  store.forgetKeys()
  assert.equal(store.storedKey(), null)
})

test('when storage is blocked the key lives on the window for the tab', () => {
  install({ broken: true })
  const store = createKeyStore(names)
  address.hash = '#k=abc'
  assert.equal(store.captureKeyFromAddress(), true)
  assert.equal(window.__k, 'abc')
  assert.equal(store.newKey(), 'abc')
  store.keepKey('abc')
  assert.equal(window.__k, 'abc')
  assert.equal(store.storedKey(), null)
  store.forgetKeys()
  assert.equal(window.__k, undefined)
  assert.equal(store.newKey(), null)
})

test('the creator store keeps its storage names', () => {
  address.hash = '#k=priya.secret'
  creator.captureKeyFromAddress()
  assert.equal(storage.get('moodyeat:creator_key_new'), 'priya.secret')
  creator.keepKey('priya.secret')
  assert.equal(storage.get('moodyeat:creator_key'), 'priya.secret')
  assert.equal(creator.storedKey(), 'priya.secret')
  assert.equal(storage.has('moodyeat:creator_key_new'), false)
  install({ broken: true })
  address.hash = '#k=priya.secret'
  creator.captureKeyFromAddress()
  assert.equal(window.__moodyeatNewKey, 'priya.secret')
  creator.forgetKeys()
  assert.equal(window.__moodyeatNewKey, undefined)
})

test('the inbox store has names of its own', () => {
  address.hash = '#k=inboxsecret'
  inbox.captureKeyFromAddress()
  assert.equal(storage.get('moodyeat:inbox_key_new'), 'inboxsecret')
  inbox.keepKey('inboxsecret')
  assert.deepEqual([...storage.keys()], ['moodyeat:inbox_key'])
  assert.equal(creator.storedKey(), null)
  assert.equal(creator.newKey(), null)
  install({ broken: true })
  address.hash = '#k=inboxsecret'
  inbox.captureKeyFromAddress()
  assert.equal(window.__moodyeatInboxKey, 'inboxsecret')
  assert.equal(window.__moodyeatNewKey, undefined)
})

test('the two stores forget separately', () => {
  creator.keepKey('c')
  inbox.keepKey('i')
  inbox.forgetKeys()
  assert.equal(creator.storedKey(), 'c')
  assert.equal(inbox.storedKey(), null)
})
