// The analytics tracker is a fixed copy kept in public/, and the tag in
// index.html is what keeps it from loading from, or telling, anyone else.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8')
const html = read('index.html').replace(/<!--[\s\S]*?-->/g, '')
const scripts = [...html.matchAll(/<script\b([^>]*)>/g)].map((m) => m[1])
const tracker = scripts.find((attrs) => attrs.includes('data-website-id'))

test('the tracker copy matches the SHA-256 in its header', () => {
  const file = read('public/site-events.js')
  const code = file.slice(file.indexOf('*/\n') + 3)
  const [, recorded] = /SHA-256: ([0-9a-f]{64})/.exec(file)
  assert.equal(createHash('sha256').update(code).digest('hex'), recorded)
})

test('index.html loads no script from another server', () => {
  for (const attrs of scripts) {
    const src = /\ssrc="([^"]*)"/.exec(attrs)?.[1]
    if (src !== undefined) assert.match(src, /^\/(?!\/)/)
  }
})

test('the tracker tag keeps its settings', () => {
  for (const attr of [
    'src="/site-events.js"',
    'data-host-url="https://gateway.umami.is"',
    'data-website-id="4f8f2eac-9e9d-44e9-a11a-e68ad70bdf6f"',
    'data-domains="moodyeat.in,www.moodyeat.in"',
    'data-exclude-search="true"',
    'data-exclude-hash="true"',
    'data-do-not-track="true"',
    'data-before-send="__moodyeatBeforeSend"',
  ]) {
    assert.ok(tracker.includes(attr), attr)
  }
})

test("a creator's key leaves the address bar before the tracker is loaded", () => {
  const capture = html.indexOf('moodyeat:creator_key_new')
  assert.ok(capture > -1)
  assert.ok(capture < html.indexOf('src="/site-events.js"'))
})

test("the inbox's key leaves the address bar before the tracker is loaded", () => {
  const capture = html.indexOf('moodyeat:inbox_key_new')
  assert.ok(capture > -1)
  assert.ok(capture < html.indexOf('src="/site-events.js"'))
})

test('the function the tracker calls before sending is defined before it loads', () => {
  const defined = html.indexOf('window.__moodyeatBeforeSend =')
  assert.ok(defined > -1)
  assert.ok(defined < html.indexOf('src="/site-events.js"'))
})

/** What the tracker would send about a page, by the function in index.html. */
function sent(payload, path = '/') {
  const window = {}
  const [, code] = /<script>([\s\S]*?)<\/script>/.exec(html)
  const location = { pathname: path, hash: '' }
  new Function('window', 'location', code)(window, location)
  return window.__moodyeatBeforeSend('event', payload)
}

test('a group vote is counted without the code that opens it', () => {
  // The tracker writes our own pages as paths, in both places.
  for (const address of ['/v/abcd2345', 'https://www.moodyeat.in/v/abcd2345', '/V/abcd2345/?a=1#b']) {
    const { url, referrer, name } = sent({ url: address, referrer: address, name: 'vote_cast' })
    assert.doesNotMatch(url + referrer, /abcd2345/)
    assert.match(url, /\/v\//i)
    assert.equal(name, 'vote_cast')
  }
  assert.equal(sent({ url: '/v/abcd2345', referrer: '' }).url, '/v/')
  assert.equal(sent({ url: '/q/abcd2345', referrer: '/v/wxyz6789' }).referrer, '/v/')
})

test('every other page is counted as it is, and nothing makes it throw', () => {
  for (const address of ['/', '/q/abcd2345', '/quests/date', '/by/v', 'https://www.instagram.com/']) {
    assert.deepEqual(sent({ url: address, referrer: address }), { url: address, referrer: address })
  }
  assert.equal(sent({ url: '/inbox' }), null)
  for (const odd of [undefined, null, {}, { url: 7, referrer: null }, 'text', Object.freeze({ url: '/v/x' })]) {
    assert.doesNotThrow(() => sent(odd))
  }
})
