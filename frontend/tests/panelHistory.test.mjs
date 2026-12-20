// An open panel's step in the browser's history, against a stand-in browser.

import assert from 'node:assert/strict'
import { afterEach, beforeEach, test } from 'node:test'
import { loadSource } from './loadSource.mjs'

let entries = [{ url: '/', state: null }]
let at = 0
/** Addresses the router was told about. */
let heard = []
const listeners = []

const history = {
  get state() {
    return structuredClone(entries[at].state)
  },
  pushState(state, _title, url = entries[at].url) {
    entries.splice(at + 1, Infinity, { state: structuredClone(state), url })
    at += 1
  },
  replaceState(state, _title, url = entries[at].url) {
    const path = url.replace('https://site.test', '')
    entries[at] = { state: structuredClone(state), url: path }
  },
  // Like a browser's, a move arrives a moment later.
  go(delta) {
    setTimeout(() => {
      if (!entries[at + delta]) return
      at += delta
      let stopped = false
      const event = {
        state: history.state,
        stopImmediatePropagation: () => (stopped = true),
      }
      for (const listen of listeners) if (!stopped) listen(event)
    }, 1)
  },
}
globalThis.window = {
  history,
  location: {
    get href() {
      return `https://site.test${entries[at].url}`
    },
  },
  addEventListener: (_type, listen) => listeners.push(listen),
  setTimeout: (...args) => setTimeout(...args),
}
const { onPanelStep, pageShown, panelOpened } = await loadSource(
  'lib/panelHistory.ts',
)
// The router, after us: it shows the page it is told about.
listeners.push(() => {
  heard.push(entries[at].url)
  pageShown(entries[at].state?.key ?? 'default')
})
/** The router opens a page, over the entry on top or after it. */
function show(url, key, { replace = false } = {}) {
  const idx = (history.state?.idx ?? 0) + (replace ? 0 : 1)
  history[replace ? 'replaceState' : 'pushState']({ idx, key }, '', url)
  pageShown(key)
}

const settled = () => new Promise((resolve) => setTimeout(resolve, 20))
const back = () => {
  history.go(-1)
  return settled()
}
const where = () => `${entries[at].url} ${entries[at].state.idx}`

let open = []
/** A panel as a page would have it: open until something closes it. */
function panel(name) {
  const shown = { name, open: true }
  const close = () => {
    if (!shown.open) return
    shown.open = false
    open = open.filter((other) => other !== shown)
    closed()
  }
  const closed = panelOpened(close)
  shown.close = close
  open.push(shown)
  return shown
}

beforeEach(() => {
  entries = [
    { url: '/saved', state: { idx: 0, key: 'saved' } },
    { url: '/', state: { idx: 1, key: 'home' } },
  ]
  at = 1
  heard = []
  pageShown('home')
})
afterEach(async () => {
  for (const left of [...open]) left.close()
  await settled()
})

test('Back closes the panel, and the page stays as it is', async () => {
  const planner = panel('planner')
  await settled()
  assert.equal(entries.length, 3)
  assert.equal(entries[2].url, '/')
  assert.equal(entries[2].state.idx, 2)

  await back()
  assert.equal(planner.open, false)
  assert.equal(where(), '/ 1')
  assert.deepEqual(heard, [])
})

test('a panel closed by its own button leaves no step behind', async () => {
  for (let times = 0; times < 3; times++) {
    const planner = panel('planner')
    await settled()
    planner.close()
    await settled()
  }
  assert.equal(where(), '/ 1')
  assert.deepEqual(heard, [])

  await back()
  assert.equal(where(), '/saved 0')
  assert.deepEqual(heard, ['/saved'])
})

test('one panel making way for another keeps the same step', async () => {
  const edit = panel('edit')
  await settled()
  const question = panel('question')
  edit.close()
  await settled()
  assert.equal(entries.length, 3)

  await back()
  assert.equal(question.open, false)
  assert.equal(where(), '/ 1')
})

test('a panel opened just after another has closed stays open', async () => {
  const share = panel('share')
  await settled()
  share.close()
  await Promise.resolve() // the step back has been asked for, not yet made
  const swap = panel('swap')
  await settled()
  assert.equal(swap.open, true)
  assert.equal(where(), '/ 2')

  await back()
  assert.equal(swap.open, false)
  assert.equal(where(), '/ 1')
  assert.deepEqual(heard, [])
})

test('a panel on top of another closes first', async () => {
  const share = panel('share')
  const card = panel('card')
  await settled()
  assert.equal(entries.length, 4)

  await back()
  assert.deepEqual([share.open, card.open], [true, false])
  await back()
  assert.equal(share.open, false)
  assert.equal(where(), '/ 1')
})

test('closing both at once takes both steps away', async () => {
  const share = panel('share')
  const card = panel('card')
  await settled()
  share.close()
  card.close()
  await settled()
  assert.equal(where(), '/ 1')
  assert.deepEqual(heard, [])
})

test('a page opened from a panel takes the place of its step', async () => {
  const planner = panel('planner')
  await settled()
  assert.equal(onPanelStep(), true)
  show('/quest/1', 'quest', { replace: true })
  planner.close()
  await settled()
  assert.equal(where(), '/quest/1 2')
  assert.equal(onPanelStep(), false)

  await back()
  assert.equal(where(), '/ 1')
  assert.deepEqual(heard, ['/'])
})

test('an address given while the panel was open stays with the page', async () => {
  show('/q/abc', 'shared', { replace: true })
  const swap = panel('swap')
  await settled()
  history.replaceState(history.state, '', '/quest/1')
  swap.close()
  await settled()
  assert.equal(where(), '/quest/1 1')
  assert.deepEqual(entries[1].state, { idx: 1, key: 'shared' })
})

test('a page that changes under an open panel gives it a new step', async () => {
  const share = panel('share')
  await settled()
  // A shuffled plan takes the place of the entry on top, which is the step.
  show('/quest/2', 'shuffled', { replace: true })
  share.close() // what the hook does when the page changes ...
  const again = panel('share') // ... and at once again
  await settled()
  assert.equal(where(), '/quest/2 3')

  await back()
  assert.equal(again.open, false)
  assert.equal(where(), '/quest/2 2')
  assert.deepEqual(heard, [])
})

test('going back past the page closes the panel and tells the router', async () => {
  const planner = panel('planner')
  await settled()
  history.go(-2)
  await settled()
  assert.equal(planner.open, false)
  assert.equal(where(), '/saved 0')
  assert.deepEqual(heard, ['/saved'])
})

test('a step that was left behind is passed over', async () => {
  const planner = panel('planner')
  await settled()
  show('/quest/1', 'quest')
  planner.close()
  await settled()
  assert.equal(where(), '/quest/1 3')

  await back()
  assert.equal(where(), '/ 1')
  assert.deepEqual(heard, ['/'])
})

test('Forward after Back leaves the page alone', async () => {
  const share = panel('share')
  await settled()
  await back()
  assert.equal(share.open, false)

  history.go(1)
  await settled()
  assert.equal(where(), '/ 1')
  assert.deepEqual(heard, [])
})

test('Forward does not bring back an address from before', async () => {
  show('/q/abc', 'shared', { replace: true })
  panel('swap')
  await settled()
  await back()
  history.replaceState(history.state, '', '/quest/1') // a stop was removed

  history.go(1)
  await settled()
  assert.equal(where(), '/quest/1 1')
  assert.deepEqual(heard, [])
})

test('the page a visit starts on has no name in the history', async () => {
  entries = [{ url: '/', state: { idx: 0 } }]
  at = 0
  pageShown('default')
  const planner = panel('planner')
  await settled()
  await back()
  assert.equal(planner.open, false)
  assert.equal(where(), '/ 0')
  assert.deepEqual(heard, [])
})
