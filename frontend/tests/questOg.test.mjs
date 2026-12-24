// What a chat app is shown for a link. Run with `npm test`.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test, { afterEach } from 'node:test'
import handler from '../api/quest-og.js'

const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8')
const realFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = realFetch
})

async function preview(path) {
  const asked = []
  globalThis.fetch = async (url) => {
    asked.push(String(url))
    if (String(url).endsWith('/index.html')) return new Response(page)
    return new Response(
      JSON.stringify({
        title: 'Dinner at Olive',
        occasion: 'date',
        total_duration_minutes: 133,
        stops: [{ place: { name: 'Olive Bistro' } }],
      }),
    )
  }
  const headers = {}
  let body = ''
  const res = {
    setHeader: (name, value) => (headers[name] = value),
    end: (text) => (body = text),
  }
  await handler({ url: path, headers: { host: 'site.test' } }, res)
  return { asked, headers, body, status: res.statusCode }
}

const meta = (body, name) =>
  new RegExp(`(?:property|name)="${name}"\\s+content="([^"]*)"`).exec(body)?.[1]

test('a present gives nothing away, and our server is not asked about it', async () => {
  for (const path of ['/g/abcd2345', '/g/x']) {
    const { asked, headers, body, status } = await preview(path)
    assert.equal(status, 200)
    assert.deepEqual(asked, ['https://site.test/index.html'], path)
    assert.doesNotMatch(body, /Olive/)
    assert.match(body, /<title>Someone wrapped you an evening<\/title>/)
    assert.equal(meta(body, 'og:title'), 'Someone wrapped you an evening')
    assert.equal(meta(body, 'og:description'), 'Tap to unwrap it.')
    assert.equal(meta(body, 'og:image'), 'https://site.test/og-gift.jpg')
    assert.equal(meta(body, 'twitter:image'), 'https://site.test/og-gift.jpg')
    // The names are after the "#", which is not in any address we could name.
    assert.equal(meta(body, 'og:url'), undefined)
    assert.equal(headers['X-Robots-Tag'], 'noindex')
    assert.match(body, /<meta name="robots" content="noindex" \/>/)
  }
})

test('/gift is an offer that search engines may list', async () => {
  const { asked, headers, body } = await preview('/gift')
  assert.deepEqual(asked, ['https://site.test/index.html'])
  assert.equal(meta(body, 'og:title'), 'Forgot a present? Give them an evening.')
  assert.equal(
    meta(body, 'og:description'),
    'Plan it, wrap it, send it. They unwrap it on their phone.',
  )
  assert.equal(meta(body, 'og:image'), 'https://site.test/og-gift.jpg')
  assert.equal(meta(body, 'og:url'), 'https://site.test/gift')
  assert.equal(headers['X-Robots-Tag'], undefined)
  assert.doesNotMatch(body, /noindex/)
})

test('/nye asks the question the story asks, with its own picture', async () => {
  for (const path of ['/nye', '/nye/']) {
    const { asked, headers, body } = await preview(path)
    assert.deepEqual(asked, ['https://site.test/index.html'], path)
    assert.match(body, /<title>What&#39;s the plan for New Year&#39;s Eve\?<\/title>/)
    assert.match(meta(body, 'og:description'), /^Dinner first, then somewhere to be at midnight\./)
    assert.equal(meta(body, 'og:image'), 'https://site.test/og-nye.jpg')
    assert.equal(meta(body, 'twitter:image'), 'https://site.test/og-nye.jpg')
    assert.equal(headers['X-Robots-Tag'], undefined)
  }
})

test('a shared quest still shows its title and stops', async () => {
  const { asked, headers, body } = await preview('/q/abcd2345')
  assert.equal(asked.length, 2)
  assert.match(body, /Dinner at Olive — MoodyEat/)
  assert.match(body, /Olive Bistro/)
  // In fives, like the times on the page.
  assert.match(meta(body, 'og:description'), / · 2h 10m /)
  assert.equal(headers['X-Robots-Tag'], 'noindex')
  assert.doesNotMatch(body, /og-gift|og-nye/)
})
