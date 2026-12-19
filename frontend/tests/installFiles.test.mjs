// What makes the site installable on a phone: the manifest, its icons, and the
// page shown without a signal. A wrong path or size here fails silently.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'

const at = (path) => new URL(`../${path}`, import.meta.url)
const read = (path) => readFileSync(at(path), 'utf8')
const manifest = JSON.parse(read('public/manifest.webmanifest'))

/** "192x192", from a PNG's own header. */
function pngSize(path) {
  const bytes = readFileSync(at(path))
  assert.equal(bytes.toString('latin1', 1, 4), 'PNG', path)
  return `${bytes.readUInt32BE(16)}x${bytes.readUInt32BE(20)}`
}

/** public/sw.js run with stand-ins for the browser. */
function loadWorker(fetch) {
  const handlers = {}
  const stored = new Map()
  const deleted = []
  const preload = { on: false }
  vm.runInNewContext(read('public/sw.js'), {
    self: {
      addEventListener: (type, handler) => (handlers[type] = handler),
      skipWaiting: async () => {},
      clients: { claim: async () => {} },
      registration: { navigationPreload: { enable: async () => (preload.on = true) } },
    },
    caches: {
      open: async () => ({ add: async ({ url }) => stored.set(url, `stored ${url}`) }),
      keys: async () => ['offline-0', 'offline-1'],
      delete: async (name) => deleted.push(name),
      match: async (url) => stored.get(url),
    },
    Request: class {
      constructor(url) {
        this.url = url
      }
    },
    Response: { error: () => 'network error' },
    fetch,
  })
  const run = async (type) => {
    let work
    handlers[type]({ waitUntil: (promise) => (work = promise) })
    await work
  }
  const answer = (mode, preloadResponse) => {
    let reply
    handlers.fetch({
      request: { mode },
      preloadResponse,
      respondWith: (promise) => (reply = promise),
    })
    return reply
  }
  return { run, answer, stored, deleted, preload }
}

test('the manifest has what a phone needs to install the site', () => {
  assert.equal(manifest.name, 'MoodyEat')
  assert.equal(manifest.start_url, '/')
  assert.equal(manifest.display, 'standalone')
  assert.ok(manifest.icons.some((icon) => icon.purpose === 'maskable'))
  assert.ok(read('index.html').includes(`name="theme-color" content="${manifest.theme_color}"`))
})

test('every icon exists at the size it claims', () => {
  for (const { src, sizes } of manifest.icons) assert.equal(pngSize(`public${src}`), sizes, src)
  for (const size of ['192x192', '512x512'])
    assert.ok(manifest.icons.some((icon) => icon.sizes === size && !icon.purpose), size)
  assert.equal(pngSize('public/icons/apple-touch-icon.png'), '180x180')
})

test('the site and the guides link the manifest and the iPhone icon', () => {
  for (const page of ['index.html', 'scripts/generate-guides.mjs']) {
    assert.match(read(page), /<link rel="manifest" href="\/manifest\.webmanifest"/, page)
    assert.match(read(page), /<link rel="apple-touch-icon" href="\/icons\/apple-touch-icon\.png"/, page)
  }
})

test('the service worker keeps the offline page and nothing else', async () => {
  const worker = loadWorker(async () => 'live page')
  await worker.run('install')
  await worker.run('activate')
  assert.equal(await worker.answer('navigate'), 'live page')
  // Scripts, photos and calls to the server are left to the browser.
  for (const mode of ['cors', 'no-cors', 'same-origin']) assert.equal(worker.answer(mode), undefined)
  assert.deepEqual([...worker.stored.keys()], ['/offline.html'])
  assert.deepEqual(worker.deleted, ['offline-0'])
})

test('a page the browser has already started loading is not asked for twice', async () => {
  let asked = 0
  const worker = loadWorker(async () => {
    asked += 1
    return 'second copy'
  })
  await worker.run('activate')
  assert.equal(worker.preload.on, true)
  assert.equal(await worker.answer('navigate', Promise.resolve('first copy')), 'first copy')
  assert.equal(asked, 0)
})

test('a page that cannot be reached becomes the offline page', async () => {
  const noSignal = async () => {
    throw new TypeError('Failed to fetch')
  }
  const worker = loadWorker(noSignal)
  await worker.run('install')
  assert.equal(await worker.answer('navigate'), 'stored /offline.html')
  assert.equal(await worker.answer('navigate', noSignal()), 'stored /offline.html')
})
