// The generated guide pages: counted, linked to the app, and titled for search.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { loadSource } from './loadSource.mjs'

const { shownTimes } = await loadSource('lib/startTime.ts')
const here = path.dirname(fileURLToPath(import.meta.url))
const scriptPath = path.join(here, '..', 'scripts', 'generate-guides.mjs')
const snapshot = JSON.parse(
  readFileSync(path.join(here, '..', 'scripts', 'curated-snapshot.json'), 'utf8'),
)
const indexHtml = readFileSync(path.join(here, '..', 'index.html'), 'utf8').replace(
  /<!--[\s\S]*?-->/g,
  '',
)

const slugify = (title) =>
  title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/(^-|-$)/g, '')

let outDir
const read = (rel) => readFileSync(path.join(outDir, rel), 'utf8')

const quests = snapshot.cities.flatMap((city) =>
  city.quests.map((quest) => ({ city, quest, rel: `guides/${city.key}/${slugify(quest.title)}/index.html` })),
)
const hubs = ['guides/index.html', ...snapshot.cities.map((c) => `guides/${c.key}/index.html`)]

before(() => {
  outDir = mkdtempSync(path.join(tmpdir(), 'guides-'))
  execFileSync(process.execPath, [scriptPath, outDir], { stdio: 'pipe' })
})
after(() => rmSync(outDir, { recursive: true, force: true }))

const contentPages = () => [...quests.map((q) => q.rel), ...hubs]
const trackerTags = (html) =>
  [...html.matchAll(/<script\b([^>]*)>/g)].map((m) => m[1]).filter((a) => a.includes('data-website-id'))
const attrsOf = (s) =>
  Object.fromEntries([...s.matchAll(/([^\s=]+)(?:="([^"]*)")?/g)].map((m) => [m[1], m[2] ?? '']))
const esc = (x) => x.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;')
const tag = (html, re) => re.exec(html)?.[1] ?? ''

test('every quest has a page with two links to its own preview and none to others', () => {
  for (const { quest, rel } of quests) {
    const html = read(rel)
    const links = [...html.matchAll(/href="(\/quest\/preview\/[^"]*)"/g)].map((m) => m[1])
    assert.equal(links.length, 2, rel)
    for (const l of links) assert.equal(l, `/quest/preview/${quest.id}`, rel)
  }
})

test('the times on a guide are the ones the app shows', () => {
  const spoken = (hhmm) => {
    const [hour, minute] = hhmm.split(':').map(Number)
    const past = minute ? `:${String(minute).padStart(2, '0')}` : ''
    return `${hour % 12 || 12}${past}${hour < 12 ? 'am' : 'pm'}`
  }
  for (const { quest, rel } of quests) {
    const found = [...read(rel).matchAll(/<p class="meta">(\S+ – \S+)/g)].map((m) => m[1])
    const expected = quest.stops.map((s) => {
      const { start, end } = shownTimes(s)
      return `${spoken(start)} – ${spoken(end)}`
    })
    assert.deepEqual(found, expected, rel)
  }
})

test('every content page has exactly one tracker tag with the right settings', () => {
  for (const rel of contentPages()) {
    const found = trackerTags(read(rel))
    assert.equal(found.length, 1, rel)
    const attrs = found[0]
    for (const a of [
      'src="/site-events.js"',
      'data-host-url="https://gateway.umami.is"',
      'data-domains="moodyeat.in,www.moodyeat.in"',
      'data-exclude-search="true"',
      'data-exclude-hash="true"',
      'data-do-not-track="true"',
    ]) {
      assert.ok(attrs.includes(a), `${rel}: ${a}`)
    }
    assert.ok(!attrs.includes('data-before-send'), rel)
  }
})

test("the guide tag matches index.html's tag apart from data-before-send", () => {
  const source = attrsOf(trackerTags(indexHtml)[0])
  const guide = attrsOf(trackerTags(read(hubs[0]))[0])
  for (const [k, v] of Object.entries(source)) {
    if (k === 'data-before-send') continue
    assert.equal(guide[k], v, k)
  }
  assert.ok(!('data-before-send' in guide))
})

test('no content page loads a script from another server', () => {
  for (const rel of contentPages()) {
    for (const m of read(rel).matchAll(/<script\b[^>]*\ssrc="([^"]*)"/g)) {
      assert.match(m[1], /^\/(?!\/)/, rel)
    }
  }
})

test('every content page installs like the rest of the site', () => {
  for (const rel of contentPages()) {
    const html = read(rel)
    assert.ok(html.includes('<link rel="manifest" href="/manifest.webmanifest">'), rel)
    assert.ok(html.includes('<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">'), rel)
    // Declines Chrome's own install bar, as src/main.tsx does for the app.
    assert.match(html, /'beforeinstallprompt', \(event\) => event\.preventDefault\(\)/, rel)
  }
})

test('redirect stubs carry no tracker tag', () => {
  const html = read('guides/jubilee-hills-slow-burn/index.html')
  assert.ok(html.includes('http-equiv="refresh"'))
  assert.equal(trackerTags(html).length, 0)
  assert.ok(!html.includes('<script'))
})

test('titles are unique and lead with what people search', () => {
  const titles = contentPages().map((rel) => tag(read(rel), /<title>([^<]*)<\/title>/))
  assert.equal(new Set(titles).size, titles.length)
  const first = quests.find((q) => q.quest.occasion === 'date')
  const title = tag(read(first.rel), /<title>([^<]*)<\/title>/)
  assert.ok(
    title.startsWith(`Date idea in ${first.city.name}${first.quest.title.includes(':') ? ' - ' : ': '}${first.quest.title}`.replaceAll('&', '&amp;')),
    title,
  )
})

test('sitemap lists every page once', () => {
  const locs = [...read('sitemap.xml').matchAll(/<loc>/g)].length
  assert.equal(locs, 2 + quests.length + snapshot.cities.length + 1)
})

test('generated headings and descriptions avoid "evening" and em dashes', () => {
  const bad = /evening|—/i
  for (const rel of contentPages()) {
    const html = read(rel)
    const isQuest = quests.some((q) => q.rel === rel)
    const parts = [
      ...html.matchAll(/<title>([^<]*)<\/title>/g),
      ...html.matchAll(/<h2 class="section">([^<]*)<\/h2>/g),
      ...html.matchAll(/<meta name="description" content="([^"]*)"/g),
      ...(isQuest ? [] : html.matchAll(/<h1>([^<]*)<\/h1>/g)),
    ].map((m) => m[1])
    // Place names and quest titles come from the snapshot; leave them out.
    for (const p of parts) {
      let text = p
      for (const { quest } of quests) {
        for (const stop of quest.stops) text = text.replaceAll(esc(stop.place.name), '')
        text = text.replaceAll(esc(quest.title), '')
      }
      assert.ok(!bad.test(text), `${rel}: ${p}`)
    }
  }
})

test('a colon in the quest title is replaced by a hyphen in the page title', () => {
  for (const { quest, rel } of quests) {
    const title = tag(read(rel), /<title>([^<]*)<\/title>/)
    const before = title.slice(0, title.indexOf(esc(quest.title)))
    assert.ok(before.endsWith(quest.title.includes(':') ? ' - ' : ': '), title)
  }
})

test('titles stay short and carry the brand when it fits', () => {
  for (const rel of contentPages()) {
    const title = tag(read(rel), /<title>([^<]*)<\/title>/)
    assert.ok(title.length <= 90, title)
    if (!title.endsWith(' | MoodyEat')) assert.ok(title.length + ' | MoodyEat'.length > 65, title)
  }
})
