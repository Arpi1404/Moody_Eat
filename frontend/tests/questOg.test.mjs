// What a chat app is shown for a link. Run with `npm test`.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test, { afterEach } from 'node:test'
import handler, { votePreview } from '../api/quest-og.js'
import { loadSource } from './loadSource.mjs'

const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8')
const realFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = realFetch
})

const QUEST = {
  title: 'Dinner at Olive',
  occasion: 'date',
  total_duration_minutes: 133,
  stops: [{ place: { name: 'Olive Bistro' } }],
}

/** `answer`: what our server says, a Response of its own, or an Error for no
 * answer at all. */
async function preview(path, answer = QUEST) {
  const asked = []
  globalThis.fetch = async (url) => {
    asked.push(String(url))
    if (String(url).endsWith('/index.html')) return new Response(page)
    if (answer instanceof Error) throw answer
    return answer instanceof Response ? answer : new Response(JSON.stringify(answer))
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

test('a quest made from a card is not called a date in a chat', async () => {
  const { companyOf } = await loadSource('lib/questCards.ts')
  for (const occasion of ['date', 'friends']) {
    const quest = { ...QUEST, occasion, card: 'blind_order' }
    const { body } = await preview('/q/abcd2345', quest)
    assert.ok(meta(body, 'og:description').startsWith(`${companyOf(quest)} · 1 stops · `), occasion)
  }
  const { body } = await preview('/q/abcd2345', { ...QUEST, card: null })
  assert.match(meta(body, 'og:description'), /^Date night · /)
})

// What the server says to somebody who has not voted, and once it is over.
const VOTE = { day: '2099-12-31', closed: false, votes: 3, results: null }
const OVER = { ...VOTE, closed: true, winner: 0, results: [{ votes: 3, names: ['Meera'] }] }

test("a vote's preview asks the question and gives no names", async () => {
  for (const path of ['/v/abcd2345', '/v/abcd2345/']) {
    const { asked, headers, body, status } = await preview(path, VOTE)
    assert.equal(status, 200)
    assert.equal(asked.length, 2)
    assert.match(asked[1], /\/api\/vote\/abcd2345\?plans=0$/)
    assert.match(body, /<title>New Year&#39;s Eve: which one\?<\/title>/)
    assert.equal(meta(body, 'og:title'), 'New Year&#39;s Eve: which one?')
    assert.equal(meta(body, 'og:description'), 'Tap the one you want. No sign-up, no app.')
    assert.equal(meta(body, 'og:image'), 'https://site.test/og-vote.jpg')
    assert.equal(meta(body, 'twitter:image'), 'https://site.test/og-vote.jpg')
    assert.equal(headers['X-Robots-Tag'], 'noindex')
    assert.match(body, /<meta name="robots" content="noindex" \/>/)
    // Minutes: it must stop asking soon after the vote is over.
    assert.match(headers['Cache-Control'], /s-maxage=300$/)
  }
})

test('a vote that is over says so, and still gives no names', async () => {
  const { body } = await preview('/v/abcd2345', OVER)
  assert.equal(meta(body, 'og:title'), 'New Year&#39;s Eve: it&#39;s decided.')
  assert.equal(meta(body, 'og:description'), 'Tap to see the plan.')
  assert.doesNotMatch(body, /Meera/)
})

test('a vote is asked about without its day when our server cannot tell', async () => {
  const gone = new Response('{"detail":{"code":"vote_not_found"}}', { status: 404 })
  for (const answer of [{ ...VOTE, day: null }, gone, new Error('no answer'), new Response('<h1>')]) {
    const { body, status } = await preview('/v/abcd2345', answer)
    assert.equal(status, 200)
    assert.equal(meta(body, 'og:title'), 'Which one?')
  }
  // Not a code: nothing of it goes into a question to our server.
  for (const path of ['/v/', '/v/..%2Fquest', '/v/abcd2345/ballot']) {
    const { asked, body } = await preview(path, VOTE)
    assert.deepEqual(asked, ['https://site.test/index.html'], path)
    assert.equal(meta(body, 'og:title'), 'Which one?')
  }
})

test('the preview names a day as the page does', async () => {
  const { voteQuestion } = await loadSource('lib/vote.ts')
  for (const now of [new Date(2026, 11, 20, 9), new Date(2027, 1, 27, 23, 59)]) {
    for (let ahead = -20; ahead < 380; ahead += 1) {
      const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + ahead)
      const iso = [day.getFullYear(), day.getMonth() + 1, day.getDate()]
        .map((part) => String(part).padStart(2, '0'))
        .join('-')
      assert.equal(votePreview({ day: iso }, now).title, voteQuestion(iso, now))
    }
  }
  assert.equal(votePreview({ day: 'soon' }, new Date()).title, 'Which one?')
})

test('every kind of shared link is kept out of search, and shown to chats', () => {
  const { headers, rewrites } = JSON.parse(
    readFileSync(new URL('../vercel.json', import.meta.url), 'utf8'),
  )
  for (const source of ['/q/:path*', '/quest/:path*', '/g/:path*', '/v/:path*']) {
    assert.deepEqual(headers.find((rule) => rule.source === source)?.headers, [
      { key: 'X-Robots-Tag', value: 'noindex' },
    ])
    const rule = rewrites.find((rewrite) => rewrite.source === source)
    assert.equal(rule?.destination, '/api/quest-og')
    assert.match('WhatsApp/2.24.1 A', new RegExp(rule.has[0].value.replace('(?i)', ''), 'i'))
  }
})
