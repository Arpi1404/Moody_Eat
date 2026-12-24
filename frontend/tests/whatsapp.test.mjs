// WhatsApp opened from a browser, and from one inside another app.
// Run with `npm test`.

import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { insideAnotherApp, whatsAppFromTap } = await loadSource('lib/whatsapp.ts')

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko)'
const INSTAGRAM = `${IPHONE} Mobile/23D127 Instagram 418.2.0.34.75 (iPhone16,1; iOS 26_3; en_GB; scale=3.00; IABMV/1)`
const SAFARI = `${IPHONE} Version/26.3 Mobile/15E148 Safari/604.1`

test('a browser inside another app is told from a real one', () => {
  for (const agent of [
    INSTAGRAM,
    'Mozilla/5.0 (Linux; Android 15; SM-S921B Build/AP3A.240905.015; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/143.0.0.0 Mobile Safari/537.36 Instagram 418.0.0.42.75 Android (35/15; 480dpi)',
    `${IPHONE} Mobile/15E148 [FBAN/FBIOS;FBAV/530.0.0.41.75;FBBV/1;FBDV/iPhone16,1]`,
    // Any app's own view, whatever the app.
    'Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/UD1A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/143.0.0.0 Mobile Safari/537.36',
    `${IPHONE} Mobile/15E148`,
  ]) {
    assert.equal(insideAnotherApp(agent), true, agent)
  }
  for (const agent of [
    SAFARI,
    `${IPHONE} CriOS/143.0.7499.40 Mobile/15E148 Safari/604.1`,
    'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36',
    'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/28.0 Chrome/130.0.0.0 Mobile Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.3 Safari/605.1.15',
  ]) {
    assert.equal(insideAnotherApp(agent), false, agent)
  }
  // Added to an iPhone's home screen, the site's own window looks the same.
  assert.equal(insideAnotherApp(`${IPHONE} Mobile/15E148`, true), false)
})

/** A stand-in browser; `gives` is what it answers when asked for a window. */
function browser(agent, gives) {
  const seen = { asked: 0, here: [] }
  Object.defineProperty(globalThis, 'navigator', { value: { userAgent: agent }, configurable: true })
  globalThis.window = {
    matchMedia: () => ({ matches: false }),
    open: () => {
      seen.asked += 1
      return gives
    },
    location: { assign: (url) => seen.here.push(url) },
  }
  return seen
}

const link = 'https://wa.me/?text=Tea%20%26%20cake%3F%20%F0%9F%8E%81%0Ahttps%3A%2F%2Fsite.test%2Fg%2Fx%23w%3D1'
const text = 'Tea & cake? 🎁\nhttps://site.test/g/x#w=1'

test('in a browser WhatsApp gets a window of its own, opened in the tap', () => {
  const popup = { opener: 'us', location: { href: 'about:blank' } }
  const seen = browser(SAFARI, popup)
  const whatsApp = whatsAppFromTap()
  assert.equal(seen.asked, 1)
  assert.equal(whatsApp.ownWindow, true)
  assert.equal(popup.opener, null)
  assert.equal(popup.location.href, 'about:blank')
  whatsApp.send(text)
  assert.equal(popup.location.href, link)
  assert.deepEqual(seen.here, [])
})

test('inside another app no window is asked for: the page itself goes on', () => {
  const seen = browser(INSTAGRAM, { opener: null, location: {} })
  const whatsApp = whatsAppFromTap()
  assert.equal(whatsApp.ownWindow, false)
  whatsApp.send(text)
  assert.equal(seen.asked, 0)
  assert.deepEqual(seen.here, [link])
})

test('a browser that refuses the window sends the page on as well', () => {
  const seen = browser(SAFARI, null)
  const whatsApp = whatsAppFromTap()
  assert.equal(whatsApp.ownWindow, false)
  whatsApp.send(text)
  assert.deepEqual(seen.here, [link])
})

test('with no message to send, the window that waited for it is closed', () => {
  let closed = 0
  const popup = { opener: 'us', location: { href: 'about:blank' }, close: () => (closed += 1) }
  const seen = browser(SAFARI, popup)
  whatsAppFromTap().cancel()
  assert.equal(closed, 1)
  assert.equal(popup.location.href, 'about:blank')
  assert.deepEqual(seen.here, [])
  // Inside another app there is none: the page stays as it is.
  const inside = browser(INSTAGRAM, null)
  whatsAppFromTap().cancel()
  assert.deepEqual([inside.asked, inside.here], [0, []])
})
