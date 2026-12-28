// The inline script in index.html: it moves a private link's key off the
// address bar for /manage and /inbox only, defines the function that keeps
// /inbox out of analytics, and asks early roughly where a visitor to the home
// page is. It runs here in a bare vm sandbox, as a browser would run it before
// anything else. Run with `npm test`.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'

const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8').replace(
  /<!--[\s\S]*?-->/g,
  '',
)
const inline = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1])
assert.equal(inline.length, 1, 'one inline script')
const source = inline[0]

function run({ pathname, hash = '', broken = false, known = null, fetch }) {
  const stored = new Map()
  const replaced = []
  const window = {}
  const sandbox = {
    location: { pathname, hash },
    history: { state: null, replaceState: (...args) => replaced.push(args) },
    localStorage: {
      setItem: (name, value) => {
        if (broken) throw new Error('blocked')
        stored.set(name, value)
      },
    },
    sessionStorage: {
      getItem: (name) => {
        if (broken) throw new Error('blocked')
        return name === 'moodyeat_rough_position' ? known : null
      },
    },
    window,
    ...(fetch && { fetch }),
  }
  window.window = window
  vm.createContext(sandbox)
  // A browser's global object is the window: share one set of names.
  vm.runInContext(`var window = this;\n${source}`, sandbox)
  return { stored, replaced, sandbox }
}

test('the tracker tag names the function the script defines', () => {
  assert.match(html, /data-before-send="__moodyeatBeforeSend"/)
  assert.ok(source.includes('window.__moodyeatBeforeSend = function'))
  // The script is ES5: nothing a 2012 browser could not read.
  assert.doesNotMatch(source, /=>|\bconst\b|\blet\b|`/)
})

test('/manage keeps the creator key under the creator names', () => {
  const { stored, replaced } = run({ pathname: '/manage', hash: '#k=priya.abc' })
  assert.deepEqual([...stored], [['moodyeat:creator_key_new', 'priya.abc']])
  assert.deepEqual(replaced, [[null, '', '/manage']])
})

test('/inbox keeps the inbox key under the inbox names', () => {
  const { stored, replaced } = run({ pathname: '/inbox', hash: '#k=abc_-1' })
  assert.deepEqual([...stored], [['moodyeat:inbox_key_new', 'abc_-1']])
  assert.deepEqual(replaced, [[null, '', '/inbox']])
})

test('a trailing slash is the same page', () => {
  assert.equal(run({ pathname: '/inbox/', hash: '#k=a' }).stored.size, 1)
  assert.equal(run({ pathname: '/manage/', hash: '#k=a' }).stored.size, 1)
})

test('no other path is touched', () => {
  for (const pathname of ['/', '/q/abcd2345', '/by/priya', '/inbox/x', '/inboxes', '/quest/inbox']) {
    const { stored, replaced } = run({ pathname, hash: '#k=abc' })
    assert.equal(stored.size, 0, pathname)
    assert.equal(replaced.length, 0, pathname)
  }
})

test('no key, nothing to do', () => {
  for (const pathname of ['/inbox', '/manage']) {
    const { stored, replaced } = run({ pathname, hash: '#other=1' })
    assert.equal(stored.size + replaced.length, 0)
  }
})

test('when storage throws, the key is held on the window instead', () => {
  const manage = run({ pathname: '/manage', hash: '#k=m1', broken: true })
  assert.equal(manage.sandbox.window.__moodyeatNewKey, 'm1')
  assert.equal(manage.sandbox.window.__moodyeatInboxKey, undefined)
  const inbox = run({ pathname: '/inbox', hash: '#k=i1', broken: true })
  assert.equal(inbox.sandbox.window.__moodyeatInboxKey, 'i1')
  assert.equal(inbox.sandbox.window.__moodyeatNewKey, undefined)
  assert.equal(inbox.replaced.length, 1)
})

const beforeSend = () => run({ pathname: '/' }).sandbox.window.__moodyeatBeforeSend

test('events about /inbox are dropped, whatever the shape of the URL', () => {
  const send = beforeSend()
  for (const url of [
    '/inbox',
    '/inbox/',
    '/inbox//',
    '/Inbox',
    'https://www.moodyeat.in/inbox',
    'https://www.moodyeat.in/inbox/',
    'https://www.moodyeat.in/inbox?x=1',
    'https://www.moodyeat.in/inbox#k=secret',
    'https://www.moodyeat.in:443/inbox/?a#b',
  ]) {
    for (const type of ['event', 'performance', 'error']) {
      assert.equal(send(type, { url, name: 'x' }), null, `${type} ${url}`)
    }
  }
})

test('every other event is returned untouched', () => {
  const send = beforeSend()
  for (const url of [
    '/',
    '/q/abcd2345',
    '/inboxes',
    '/inbox/extra',
    '/quest/inbox',
    '/by/inbox',
    'https://www.moodyeat.in/',
    'https://www.moodyeat.in/?next=/inbox',
    'https://inbox.example/q/abcd2345',
    '',
  ]) {
    const payload = { url, name: 'x', referrer: '/inbox' }
    assert.equal(send('event', payload), payload, url)
  }
})

test('it never throws', () => {
  const send = beforeSend()
  const hostile = {
    get url() {
      throw new Error('boom')
    },
  }
  assert.equal(send('event', hostile), hostile)
  for (const odd of [undefined, null, 0, 'text', [], { url: 5 }, { url: null }, { url: {} }]) {
    assert.doesNotThrow(() => send('event', odd))
    assert.equal(send('event', odd), odd)
  }
  assert.doesNotThrow(() => send())
})

/** Runs the script on a page and tells what it asked, and the answer it kept. */
function early(page, answer = async () => ({ ok: true, json: async () => ({ lat: 19.1, lng: 72.9 }) })) {
  const asked = []
  const fetch = (url) => {
    asked.push(url)
    return answer()
  }
  return { asked, kept: run({ ...page, fetch }).sandbox.window.__moodyeatWhere }
}

test('the home page asks where the visitor is before the app has loaded', async () => {
  const { asked, kept } = early({ pathname: '/' })
  assert.deepEqual(asked, ['/api/geo'])
  assert.deepEqual(await kept, { lat: 19.1, lng: 72.9 })
})

test('no other page asks, nor a tab that already knows', () => {
  for (const pathname of ['/q/abcd2345', '/hyderabad', '/inbox', '/manage', '/v/abcd2345']) {
    assert.deepEqual(early({ pathname }).asked, [], pathname)
  }
  assert.deepEqual(early({ pathname: '/', known: '{"lat":17.4,"lng":78.5}' }).asked, [])
})

test('an answer that never comes is left for the app to deal with', async () => {
  const refused = early({ pathname: '/' }, async () => ({ ok: false }))
  assert.equal(await refused.kept, null)
  const lost = early({ pathname: '/' }, () => Promise.reject(new TypeError('Failed to fetch')))
  await assert.rejects(lost.kept, TypeError)
  assert.deepEqual(early({ pathname: '/', broken: true }).asked, [])
  assert.equal(run({ pathname: '/' }).sandbox.window.__moodyeatWhere, undefined)
})
