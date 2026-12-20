// The map on a quest page: how Google's script is asked for, what happens when
// it does not come, and how the stops are drawn. Google itself is faked.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { drawStops, loadGoogleMaps, mapScriptUrl, onMapsRefused } =
  await loadSource('lib/googleMaps.ts')
const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8')

test('Google is told the site, not the quest link, and the region is set', () => {
  const url = new URL(mapScriptUrl('a-key'))
  assert.equal(url.origin + url.pathname, 'https://maps.googleapis.com/maps/api/js')
  assert.equal(url.searchParams.get('key'), 'a-key')
  assert.equal(url.searchParams.get('auth_referrer_policy'), 'origin')
  assert.equal(url.searchParams.get('region'), 'IN')
  assert.equal(url.searchParams.get('callback'), 'moodyeatMapsReady')
})

test('the script is fetched once, again after a failure, and not after a refusal', async () => {
  const scripts = []
  const library = {}
  globalThis.window = {}
  globalThis.document = {
    createElement: () => {
      const script = { remove: () => (script.removed = true) }
      return script
    },
    head: { append: (script) => scripts.push(script) },
  }
  globalThis.google = { maps: { importLibrary: async () => library } }

  const watchers = []
  globalThis.MutationObserver = class {
    constructor(changed) {
      this.changed = changed
      watchers.push(this)
    }
    observe() {}
    disconnect() {
      this.changed = () => {}
    }
  }

  const first = loadGoogleMaps('a-key')
  assert.equal(scripts[0].src, mapScriptUrl('a-key'))
  scripts[0].onerror()
  await assert.rejects(first)
  assert.ok(scripts[0].removed)

  const second = loadGoogleMaps('a-key')
  const third = loadGoogleMaps('a-key')
  assert.equal(scripts.length, 2)
  window.moodyeatMapsReady()
  assert.equal(await second, library)
  assert.equal(await third, library)

  let told = []
  let warning = null
  const box = { querySelector: () => warning }
  onMapsRefused(box, () => told.push('open map'))
  const stop = onMapsRefused(box, () => told.push('closed map'))
  stop()
  watchers.forEach((watcher) => watcher.changed())
  assert.deepEqual(told, [], 'tiles arriving are not a refusal')
  await loadGoogleMaps('a-key')

  warning = {}
  watchers.forEach((watcher) => watcher.changed())
  assert.deepEqual(told, ['open map'], 'a warning over the map is')
  await assert.rejects(loadGoogleMaps('a-key'))

  told = []
  window.gm_authFailure()
  assert.deepEqual(told, ['open map'])
  assert.equal(scripts.length, 2)
})

/** A stand-in for Google's map classes that places a pin as soon as it is put
 * on the map, at ten pixels a degree. */
function fakeMaps() {
  const pins = []
  const lines = []
  const moves = []
  globalThis.document = {
    createElement: () => {
      const element = {
        style: {},
        setAttribute: (name, value) => (element[name] = value),
        remove: () => pins.splice(pins.indexOf(element), 1),
      }
      return element
    },
  }
  class OverlayView {
    getPanes() {
      return { markerLayer: { append: (element) => pins.push(element) } }
    }
    getProjection() {
      return { fromLatLngToDivPixel: ({ lat, lng }) => ({ x: lng * 10, y: lat * 10 }) }
    }
    setMap(map) {
      if (!map) return this.onRemove()
      this.onAdd()
      this.draw()
    }
  }
  class Polyline {
    constructor({ path }) {
      lines.push(path)
    }
    setMap() {
      lines.pop()
    }
  }
  const map = {
    setCenter: (at) => moves.push(['centre', at]),
    setZoom: (level) => moves.push(['zoom', level]),
    fitBounds: (box) => moves.push(['fit', box]),
  }
  return { maps: { OverlayView, Polyline }, map, pins, lines, moves }
}

test('pins are numbered in order, sit on their places, and come off again', () => {
  const { maps, map, pins, lines, moves } = fakeMaps()
  const stops = [
    { lat: 3, lng: 7 },
    { lat: 1, lng: 9 },
    { lat: 2, lng: 8 },
  ]
  const clear = drawStops(maps, map, stops)
  assert.deepEqual(
    pins.map((pin) => [
      pin.textContent,
      pin.style.left,
      pin.style.top,
      pin.className,
      pin['aria-hidden'],
    ]),
    [
      ['1', '70px', '30px', 'qp-map-marker', 'true'],
      ['2', '90px', '10px', 'qp-map-marker', 'true'],
      ['3', '80px', '20px', 'qp-map-marker', 'true'],
    ],
  )
  assert.deepEqual(lines, [stops])
  assert.deepEqual(moves, [['fit', { north: 3, south: 1, east: 9, west: 7 }]])

  clear()
  assert.equal(pins.length, 0)
  assert.equal(lines.length, 0)
})

test('a single stop is centred, not zoomed in as far as it goes', () => {
  const { maps, map, moves } = fakeMaps()
  drawStops(maps, map, [{ lat: 3, lng: 7 }])
  assert.deepEqual(moves, [
    ['centre', { lat: 3, lng: 7 }],
    ['zoom', 15],
  ])
})

test('the terms carry the two notices Google asks for', () => {
  const terms = read('src/pages/LegalPage.tsx').split('export function TermsPage')[1]
  assert.match(terms, /MoodyEat includes Google Maps features and content/)
  assert.ok(terms.includes('https://maps.google.com/help/terms_maps/'))
  assert.ok(terms.includes('https://policies.google.com/privacy'))
})

test('the example settings file holds no real key', () => {
  assert.match(read('.env.example'), /^VITE_GOOGLE_MAPS_KEY=$/m)
})
