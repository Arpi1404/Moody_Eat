// A plan wrapped as a present: its link, and the words on the card.
// Run with `npm test`.

import assert from 'node:assert/strict'
import test, { afterEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const gift = await loadSource('lib/gift.ts')
const { makeGiftUrl, decodeQuestFromUrl } = await loadSource('lib/questShare.ts')

const {
  cleanWrap, encodeWrap, decodeWrap, giftFromHash, giftHash, giftWords, stopKind, noteIdeas,
  defaultPaper, homeStrip, nameSize, giftMessage, replyMessage, isGiftPath,
} = gift

const stop = (name, start, category = 'restaurant', types = []) => ({
  place: { name, types },
  category,
  time_block_start: start,
  time_block_end: start,
})

const quest = (over = {}) => ({
  id: 'q1',
  title: 'Evening out',
  occasion: 'date',
  outing_date: '2026-12-24',
  stops: [stop('Olive Bistro', '19:00'), stop('Corner Cakes', '20:38', 'cafe')],
  ...over,
})

const wrap = (over = {}) => cleanWrap({ to: 'Priya', from: 'Rohan', ...over })
const on = (day, hour = 10) => {
  const [y, m, d] = day.split('-').map(Number)
  return new Date(y, m - 1, d, hour)
}
const words = (over, now, wrapOver) => giftWords(quest(over), wrap(wrapOver), now)

const full = {
  to: 'प्रिया', from: 'रोहन 👨‍👩‍👧', note: 'आज रात 🎁', paper: 'midnight', surprise: true,
}

test('a wrap survives the trip through a link, Hindi and emoji included', () => {
  const payload = encodeWrap(cleanWrap(full))
  assert.match(payload, /^[A-Za-z0-9_-]+$/)
  assert.deepEqual(decodeWrap(payload), full)
})

test('empty values are left out of the link', () => {
  const short = JSON.parse(Buffer.from(encodeWrap(cleanWrap({})), 'base64url').toString())
  assert.deepEqual(short, { p: 'kraft' })
})

test('a broken or missing payload is a present with nothing written on it', () => {
  const blank = { to: '', from: '', note: '', paper: 'kraft', surprise: false }
  const cut = encodeWrap(cleanWrap(full)).slice(0, 20)
  for (const payload of ['', null, undefined, '!!!', cut, Buffer.from('[1]').toString('base64url'), Buffer.from('null').toString('base64url')]) {
    assert.deepEqual(decodeWrap(payload), blank, String(payload))
  }
})

test('cleanWrap never throws and refuses odd values', () => {
  for (const raw of [null, undefined, 3, 'x', [], { to: 4, note: {}, paper: 'gold', surprise: 'yes' }]) {
    const clean = cleanWrap(raw)
    assert.equal(clean.paper, 'kraft')
    assert.equal(clean.surprise, false)
    assert.equal(clean.to, '')
  }
})

test('text is cut by characters, so an emoji is never halved', () => {
  const clean = cleanWrap({ to: '🎁'.repeat(30), note: 'a'.repeat(200) })
  assert.equal(clean.to, '🎁'.repeat(24))
  assert.equal(clean.note.length, 140)
  // Half an emoji from a made-up link must not break the WhatsApp address.
  assert.doesNotThrow(() => encodeURIComponent(cleanWrap({ to: 'a\ud800' }).to))
})

test('links are taken out, and lines and hidden marks tidied', () => {
  const clean = cleanWrap({ note: 'see www.evil.com\nnow\u202e', to: 'evil.in/x' })
  assert.equal(clean.note, 'see (link removed) now')
  assert.equal(clean.to, '(link removed)')
})

test('the hash carries the wrap, and the plan when it must', () => {
  const w = encodeWrap(wrap())
  assert.deepEqual(giftFromHash(`#w=${w}`), { wrap: wrap(), questPayload: null })
  assert.equal(giftFromHash(`#w=${w}&q=dABC`).questPayload, 'dABC')
  assert.equal(giftFromHash('').wrap.to, '')
})

test('a surprise stays one when its link arrives damaged', () => {
  const hash = giftHash(wrap({ surprise: true }))
  assert.match(hash, /^#s=1&w=/)
  assert.deepEqual(giftFromHash(hash).wrap, wrap({ surprise: true }))
  // Cut short by a chat, at every length that still has the mark.
  for (let end = '#s=1'.length; end < hash.length; end++) {
    assert.equal(giftFromHash(hash.slice(0, end)).wrap.surprise, true, hash.slice(0, end))
  }
  // Any other present says nothing of the kind, whole or not.
  const plain = giftHash(wrap())
  assert.doesNotMatch(plain, /s=1/)
  assert.equal(giftFromHash(plain.slice(0, 20)).wrap.surprise, false)
})

test('the eyebrow goes by the time of the first stop', () => {
  const at = (start, to = 'Priya') =>
    giftWords(quest({ stops: [stop('A', start)] }), wrap({ to }), on('2026-12-20')).eyebrow
  assert.equal(at('09:00'), 'A morning for Priya')
  assert.equal(at('13:00'), 'An afternoon for Priya')
  assert.equal(at('18:00'), 'An evening for Priya')
  assert.equal(at('21:00'), 'An evening for Priya')
  assert.equal(at('19:00', ''), 'An evening for you')
  assert.equal(at('09:00', ''), 'A morning for you')
})

test('holidays have their own headline, unless the day has gone', () => {
  const now = on('2026-12-23')
  assert.equal(words({ outing_date: '2026-12-24' }, now).headline, 'Christmas Eve is sorted.')
  assert.equal(words({ outing_date: '2026-12-25' }, now).headline, 'Christmas is sorted.')
  assert.equal(words({ outing_date: '2026-12-31' }, now).headline, "New Year's Eve is sorted.")
  assert.equal(words({ outing_date: '2026-12-24' }, on('2026-12-24')).headline, 'Christmas Eve is sorted.')
  assert.equal(words({ outing_date: '2026-12-24' }, on('2026-12-26')).headline, "Your evening's sorted.")
})

test('other days: today, tomorrow, the weekday, then just the part of the day', () => {
  const day = { outing_date: '2026-12-17' }
  const head = (now, start = '19:00') =>
    words({ ...day, stops: [stop('A', start)] }, now).headline
  assert.equal(head(on('2026-12-17')), "Tonight's sorted.")
  assert.equal(head(on('2026-12-17'), '17:00'), "Tonight's sorted.")
  assert.equal(head(on('2026-12-17'), '16:30'), "Today's sorted.")
  assert.equal(head(on('2026-12-16', 23)), "Tomorrow's sorted.")
  assert.equal(head(on('2026-12-15')), "Thursday's sorted.")
  assert.equal(head(on('2026-12-11')), "Thursday's sorted.")
  assert.equal(head(on('2026-12-10')), "Your evening's sorted.")
  assert.equal(head(on('2026-12-18'), '09:00'), "Your morning's sorted.")
  assert.equal(head(on('2026-12-18'), '13:00'), "Your day's sorted.")
  assert.equal(words({ outing_date: null }, on('2026-12-18')).headline, "Your evening's sorted.")
})

test('the line under the headline', () => {
  const now = on('2026-12-23')
  assert.equal(words({}, now).when, '24 December, from 7 pm')
  assert.equal(words({ outing_date: '2026-12-27' }, now).when, '27 December, from 7 pm')
  assert.equal(words({ outing_date: '2026-12-23' }, now).when, 'Wednesday 23 December, from 7 pm')
  assert.equal(words({ outing_date: null }, now).when, 'From 7 pm')
})

test('a surprise hides the places and says when to be ready', () => {
  const stops = [
    stop('Secret A', '19:00'), stop('Secret B', '20:00'),
    stop('Secret C', '21:00'), stop('Secret D', '22:00'),
  ]
  const card = words({ stops }, on('2026-12-23'), { surprise: true })
  assert.equal(card.headline, 'Be ready by 7.')
  assert.equal(card.when, 'Thursday 24 December. The places are a surprise.')
  assert.deepEqual(card.stops.map((s) => s.name), [
    'Somewhere good', 'Somewhere else', 'Somewhere after that', 'One last place',
  ])
  assert.doesNotMatch(JSON.stringify(card), /Secret/)
  const later = words({ outing_date: null, stops: [stop('A', '19:30')] }, on('2026-12-23'), { surprise: true })
  assert.equal(later.headline, 'Be ready by 7:30.')
  assert.equal(later.when, 'The places are a surprise.')
})

test('every time on the card is in fives, as on the plan', () => {
  const stops = [stop('A', '19:02'), stop('B', '20:38'), stop('C', '23:58')]
  const card = words({ stops }, on('2026-12-23'))
  assert.deepEqual(card.stops.map((s) => s.time), ['7:05 pm', '8:40 pm', '12 am'])
  assert.equal(card.when, '24 December, from 7:05 pm')
  assert.equal(
    words({ stops }, on('2026-12-23'), { surprise: true }).headline,
    'Be ready by 7:05.',
  )
})

test('what each stop is for', () => {
  const kind = (category, at, types) => stopKind(stop('x', at, category, types))
  assert.equal(kind('restaurant', '11:00'), 'Breakfast')
  assert.equal(kind('restaurant', '11:30'), 'Lunch')
  assert.equal(kind('restaurant', '16:00'), 'A bite')
  assert.equal(kind('restaurant', '18:30'), 'Dinner')
  assert.equal(kind('bar', '20:00'), 'Drinks')
  assert.equal(kind('cafe', '17:30'), 'Coffee')
  assert.equal(kind('cafe', '18:00'), 'Something sweet')
  assert.equal(kind('activity', '15:00'), 'Something to do')
  assert.equal(kind('attraction', '15:00'), 'Something to see')
  assert.equal(kind('other', '15:00'), '')
  assert.equal(kind('attraction', '15:00', ['park']), 'A walk')
  assert.equal(kind('activity', '15:00', ['movie_theater']), 'A film')
  assert.equal(kind('other', '15:00', ['bowling_alley']), 'Bowling')
})

test('note ideas, with the season first', () => {
  assert.equal(noteIdeas('solo', on('2027-02-01')).length, 3)
  assert.equal(noteIdeas('family', on('2026-12-25'))[0], 'Merry Christmas. No batteries needed.')
  assert.equal(noteIdeas('date', on('2026-12-28'), '2026-12-31')[0], 'See you on the other side of midnight.')
  assert.equal(noteIdeas('date', on('2026-12-28'), '2026-12-30')[0], 'You pick the outfit. The rest is done.')
})

test('the paper we start with', () => {
  const now = on('2026-12-23')
  assert.equal(defaultPaper(quest({ outing_date: '2026-12-31' }), now), 'midnight')
  assert.equal(defaultPaper(quest(), now), 'kraft')
  assert.equal(defaultPaper(quest(), on('2027-01-01')), 'kraft')
  const later = on('2027-01-02')
  const paper = (occasion) => defaultPaper(quest({ occasion, outing_date: null }), later)
  assert.deepEqual(['date', 'solo', 'friends', 'family'].map(paper), ['berry', 'midnight', 'confetti', 'confetti'])
})

test('the home strip changes after Christmas and after New Year', () => {
  assert.equal(homeStrip(on('2026-12-25')).title, 'Forgot a present?')
  assert.equal(homeStrip(on('2026-12-26')).title, 'Give someone an evening')
  assert.equal(homeStrip(on('2027-01-01')).paper, 'kraft')
  assert.equal(homeStrip(on('2027-01-02')).paper, 'confetti')
})

test('a long name is written smaller, never broken', () => {
  assert.equal(nameSize('For Priya'), 0)
  assert.equal(nameSize('For Subramaniam'), 1)
  assert.equal(nameSize('For Venkatanarasimhan'), 2)
  assert.equal(nameSize('For Ann and Bo and Cy and D'), 1)
})

test('the messages', () => {
  assert.equal(giftMessage(wrap(), 'URL'), "Priya, this one's for you 🎁\nTap to unwrap it: URL")
  assert.equal(giftMessage(cleanWrap({}), 'URL'), "This one's for you 🎁\nTap to unwrap it: URL")
  assert.equal(
    replyMessage(quest(), wrap(), on('2026-12-23')),
    "I'm in! Thursday 24 December, 7 pm. Thank you 🎁",
  )
  assert.equal(replyMessage(quest({ outing_date: null }), wrap(), on('2026-12-23')), "I'm in! 7 pm. Thank you 🎁")
})

test('which pages are presents', () => {
  for (const path of ['/gift', '/gift/', '/g/x', '/g/abcd2345']) assert.ok(isGiftPath(path), path)
  for (const path of ['/', '/gifts', '/guides', '/g', '/q/abcd']) assert.ok(!isGiftPath(path), path)
})

const realFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = realFetch
})
globalThis.window = { location: { origin: 'https://site.test' } }

test('the gift link: names and note only after the #', async () => {
  const sent = []
  globalThis.fetch = async (url, init) => {
    sent.push(`${url} ${init.body}`)
    return new Response(JSON.stringify({ short_id: 'abcd2345' }))
  }
  const theirs = wrap({ note: 'Wear the good shoes.' })
  const url = await makeGiftUrl(quest(), theirs)
  assert.equal(url, `https://site.test/g/abcd2345#w=${encodeWrap(theirs)}`)
  assert.equal(new URL(url).search, '')
  assert.equal(sent.length, 1)
  assert.doesNotMatch(sent[0], /Priya|Rohan|good shoes/)
})

test('when the store cannot be reached the plan travels in the link', async () => {
  globalThis.fetch = async () => {
    throw new TypeError('offline')
  }
  const url = new URL(await makeGiftUrl(quest(), wrap()))
  assert.equal(url.pathname, '/g/x')
  const { wrap: read, questPayload } = giftFromHash(url.hash)
  assert.deepEqual(read, wrap())
  assert.deepEqual(await decodeQuestFromUrl(questPayload), quest())
})
