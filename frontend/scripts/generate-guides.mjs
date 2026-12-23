// Build-time SEO pages: renders the curated quests as static HTML under
// dist/guides/, plus sitemap.xml and robots.txt. Runs via the `postbuild`
// npm hook, so `npm run build` produces them automatically.
//
//   /guides/                  every city, every quest
//   /guides/<city>/           one city's quests, by occasion
//   /guides/<city>/<slug>/    one quest
//
// Data source is scripts/curated-snapshot.json — a checked-in copy so builds
// are deterministic and never depend on the backend being up. Refresh it
// after editing anything under backend/curated/:
//   cd backend && python -m scripts.export_curated

import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const DIST = process.argv[2] ? resolve(process.argv[2]) : join(__dirname, '..', 'dist')
const BASE_URL = 'https://www.moodyeat.in'

// Three wordings per occasion: a short label, the phrase that leads a quest
// page's title, and the heading of an occasion section on a city hub.
const OCCASION_WORDS = {
  date: { label: 'Date idea', title: 'Date idea in', heading: 'Date ideas in' },
  friends: {
    label: 'With friends',
    title: 'Things to do with friends in',
    heading: 'Things to do with friends in',
  },
  solo: {
    label: 'Solo',
    title: 'Things to do alone in',
    heading: 'Things to do alone in',
  },
  family: { label: 'Family outing', title: 'Family outing in', heading: 'Family outings in' },
}

function occasionWords(occasion) {
  return (
    OCCASION_WORDS[occasion] ?? {
      label: occasion,
      title: 'Things to do in',
      heading: 'Things to do in',
    }
  )
}

// The analytics tag is copied from index.html so the two cannot drift. The
// only attribute left out is data-before-send: it names a function that only
// index.html defines.
function buildTrackerTag() {
  const html = readFileSync(join(__dirname, '..', 'index.html'), 'utf8').replace(
    /<!--[\s\S]*?-->/g,
    '',
  )
  const attrs = [...html.matchAll(/<script\b([^>]*)>/g)]
    .map((m) => m[1])
    .find((a) => a.includes('data-website-id'))
  if (!attrs) {
    throw new Error(
      'generate-guides: no <script data-website-id=...> tag found in index.html; guide pages would go uncounted.',
    )
  }
  const kept = [...attrs.matchAll(/([^\s=]+)(?:="([^"]*)")?/g)]
    .filter((m) => m[1] !== 'data-before-send' && m[1] !== '/')
    .map((m) => (m[2] === undefined ? m[1] : `${m[1]}="${m[2]}"`))
  return `<script ${kept.join(' ')}></script>`
}

const TRACKER_TAG = buildTrackerTag()

// Guides used to live at /guides/<slug>/, Hyderabad only. Each old address
// forwards to where that quest is now — or to the Hyderabad page when the
// quest was retired. Values are paths under /guides/.
const LEGACY_REDIRECTS = {
  'charminar-to-chai-old-city-wander': 'hyderabad/charminar-to-chai-old-city-wander',
  'jubilee-hills-slow-burn': 'hyderabad/jubilee-hills-slow-burn',
  'hitec-city-game-night': 'hyderabad/hitec-city-game-night',
  'paradise-promenade-repeat': 'hyderabad/paradise-promenade-repeat',
  'banjara-quiet-hours': 'hyderabad/banjara-quiet-hours',
  'golconda-sunset-tolichowki-dinner': 'hyderabad/golconda-afternoon-tolichowki-dinner',
  'banjara-hills-after-dark': 'hyderabad',
  'jubilee-hills-bar-loop': 'hyderabad',
  'salar-jung-slow-looking': 'hyderabad',
  'gachibowli-green-hours': 'hyderabad',
  'necklace-road-picnic': 'hyderabad',
  'hitec-family-weekend': 'hyderabad',
  'gurgaon/brunch-then-vintage-wheels': 'gurgaon',
  'gurgaon/cyberhub-in-the-right-order': 'gurgaon',
  'gurgaon/sohna-road-jump-bowl-pizza': 'gurgaon/sohna-road-jump-then-pizza',
  'bangalore/basavanagudi-bull-temple-to-butter-dosa': 'bangalore/basavanagudi-bugle-rock-to-butter-dosa',
}

const snapshot = JSON.parse(
  readFileSync(join(__dirname, 'curated-snapshot.json'), 'utf8'),
)

// Times in fives, as the app shows them: shownTimes in src/lib/startTime.ts.
for (const stop of snapshot.cities.flatMap((c) => c.quests.flatMap((q) => q.stops))) {
  for (const [key, round] of [['time_block_start', Math.ceil], ['time_block_end', Math.floor]]) {
    const [h, m] = stop[key].split(':').map(Number)
    const minutes = (round((h * 60 + m) / 5) * 5) % (24 * 60)
    stop[key] = `${Math.floor(minutes / 60)}:${minutes % 60}`
  }
}

function esc(s) {
  return String(s ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

function slugify(title) {
  return title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/(^-|-$)/g, '')
}

function formatTime(hhmm) {
  const [hStr, mStr] = String(hhmm).split(':')
  const h = parseInt(hStr, 10)
  const m = parseInt(mStr, 10)
  const ampm = h >= 12 ? 'pm' : 'am'
  const hour = h % 12 || 12
  return m === 0 ? `${hour}${ampm}` : `${hour}:${String(m).padStart(2, '0')}${ampm}`
}

function listCities(names) {
  return names.length < 2
    ? names.join('')
    : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`
}

// The brand goes on the end of a title only while the whole thing stays short
// enough to show in a search result.
function withBrand(title) {
  const full = `${title} | MoodyEat`
  return full.length <= 65 ? full : title
}

const SHARED_CSS = `
  :root { color-scheme: light; }
  * { box-sizing: border-box; margin: 0; }
  body { background: #faf6ef; color: #3d3428; font: 16px/1.65 Georgia, 'Times New Roman', serif; }
  .wrap { max-width: 660px; margin: 0 auto; padding: 32px 20px 64px; }
  a { color: #c7522a; }
  header.site a { text-decoration: none; font-weight: 700; font-size: 18px; color: #1f1a14; }
  header.site span { color: #c7522a; }
  .eyebrow { text-transform: uppercase; letter-spacing: 0.12em; font-size: 12px; color: #c7522a; margin: 28px 0 6px; font-weight: 700; }
  h1 { font-size: 30px; line-height: 1.2; color: #1f1a14; margin-bottom: 12px; }
  h2.city { font-size: 24px; line-height: 1.2; color: #1f1a14; margin: 40px 0 0; }
  h2.city a { color: inherit; text-decoration: none; }
  .lede { font-size: 17px; margin-bottom: 24px; }
  .stop { background: #fff; border: 1px solid #e8dfd0; border-radius: 14px; padding: 18px 20px; margin: 14px 0; }
  .stop h2 { font-size: 19px; color: #1f1a14; }
  .stop .meta { font-size: 13px; color: #8a7c66; margin: 4px 0 10px; }
  .stop p { font-size: 15px; }
  .travel { font-size: 13px; color: #8a7c66; margin: 8px 4px; }
  .cta { display: block; text-align: center; background: #c7522a; color: #fff; text-decoration: none; border-radius: 999px; padding: 14px 20px; font-weight: 700; margin: 28px 0 10px; font-family: system-ui, sans-serif; }
  .cta.secondary { background: transparent; color: #c7522a; border: 1.5px solid #c7522a; }
  .more { margin-top: 36px; border-top: 1px solid #e8dfd0; padding-top: 20px; }
  .more li { margin: 6px 0; }
  h2.section { font-size: 20px; line-height: 1.25; color: #1f1a14; margin: 32px 0 4px; }
  .cities { font-size: 15px; margin: 4px 0 8px; }
  footer { margin-top: 40px; font-size: 13px; color: #8a7c66; }
  .card { display: block; background: #fff; border: 1px solid #e8dfd0; border-radius: 14px; padding: 16px 18px; margin: 12px 0; text-decoration: none; }
  .card strong { color: #1f1a14; font-size: 17px; }
  .card span { display: block; color: #8a7c66; font-size: 13px; margin-top: 4px; }
`

function pageShell({ title, description, canonical, body }) {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)}</title>
<meta name="description" content="${esc(description)}">
<link rel="canonical" href="${canonical}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="apple-mobile-web-app-title" content="MoodyEat">
<script>addEventListener('beforeinstallprompt', (event) => event.preventDefault())</script>
<meta property="og:title" content="${esc(title)}">
<meta property="og:description" content="${esc(description)}">
<meta property="og:type" content="article">
<meta property="og:url" content="${canonical}">
<meta property="og:image" content="${BASE_URL}/og-image-v2.png">
${TRACKER_TAG}
<style>${SHARED_CSS}</style>
</head>
<body><div class="wrap">
<header class="site"><a href="/">Moody<span>Eat</span></a></header>
${body}
<footer>MoodyEat plans your outing: free, no signup. <a href="/">Build a quest</a> · <a href="/guides/">All guides</a></footer>
</div></body>
</html>`
}

function questCard(entry) {
  return `<a class="card" href="${entry.path}">
<strong>${esc(entry.quest.title)}</strong>
<span>${entry.quest.stops.map((s) => esc(s.place.name)).join(' → ')}</span>
</a>`
}

function guidePage(entry, others) {
  const { quest, city } = entry
  const words = occasionWords(quest.occasion)
  const stopNames = quest.stops.map((s) => s.place.name)
  const joiner = quest.title.includes(':') ? ' - ' : ': '
  const baseTitle = `${words.title} ${city.name}${joiner}${quest.title}`
  const mins = quest.total_duration_minutes
  const lead =
    typeof mins === 'number' && mins > 0
      ? (() => {
          const h = Math.round(mins / 30) / 2
          return `About ${h === 1 ? '1 hour' : `${h} hours`}, with`
        })()
      : 'With'
  const description =
    `${words.title} ${city.name}: ${stopNames.join(', then ')}. ` +
    `${lead} timings, what to know at each stop and a map.`

  const stopsHtml = quest.stops
    .map((s, i) => {
      const travel =
        s.travel_to_next_minutes != null
          ? `<p class="travel">↓ ${s.travel_to_next_minutes} min ${esc(s.travel_mode ?? 'drive')} to the next stop</p>`
          : ''
      return `<article class="stop">
<h2>${i + 1}. ${esc(s.place.name)}</h2>
<p class="meta">${formatTime(s.time_block_start)} – ${formatTime(s.time_block_end)}${s.place.rating ? ` · ★ ${s.place.rating}` : ''}${s.place.address ? ` · ${esc(s.place.address)}` : ''}</p>
<p>${esc(s.why_this_place)}</p>
</article>${travel}`
    })
    .join('\n')

  const othersHtml = others
    .map(
      (o) =>
        `<li><a href="${o.path}">${esc(o.quest.title)}</a>: ${esc(occasionWords(o.quest.occasion).label)}</li>`,
    )
    .join('\n')

  const jsonLd = {
    '@context': 'https://schema.org',
    '@type': 'ItemList',
    name: baseTitle,
    description,
    itemListElement: quest.stops.map((s, i) => ({
      '@type': 'ListItem',
      position: i + 1,
      name: s.place.name,
      description: s.why_this_place,
    })),
  }

  const openPlan = (position) =>
    `<a class="cta" href="/quest/preview/${esc(quest.id)}" data-umami-event="guide_plan_opened" data-umami-event-position="${position}" data-umami-event-quest="${esc(quest.id)}">Open this plan on the map →</a>`

  const body = `
<p class="eyebrow">${esc(words.label)} · <a href="/guides/${city.key}/">${esc(city.name)}</a></p>
<h1>${esc(quest.title)}</h1>
<p class="lede">${esc(quest.narrative)}</p>
${openPlan('top')}
${stopsHtml}
${openPlan('bottom')}
<a class="cta secondary" href="/?city=${city.key}" data-umami-event="guide_build_own_tapped">Or plan your own in 30 seconds</a>
<p class="cities">Know your spots? <a href="/create">Build one stop by stop</a></p>
<section class="more">
<p class="eyebrow">More ${esc(city.name)} plans</p>
<ul>${othersHtml}</ul>
</section>
<script type="application/ld+json">${JSON.stringify(jsonLd)}</script>`

  return pageShell({
    title: withBrand(baseTitle),
    description,
    canonical: `${BASE_URL}${entry.path}`,
    body,
  })
}

function cityHubPage(city, entries, otherCities) {
  const byOccasion = {}
  for (const e of entries) {
    ;(byOccasion[e.quest.occasion] ??= []).push(e)
  }
  const sections = Object.entries(byOccasion)
    .map(
      ([occ, list]) => `
<h2 class="section">${esc(occasionWords(occ).heading)} ${esc(city.name)}</h2>
${list.map(questCard).join('\n')}`,
    )
    .join('\n')

  const elsewhere = otherCities
    .map((c) => `<a href="/guides/${c.key}/">${esc(c.name)}</a>`)
    .join(' · ')

  const n = entries.length
  const lead = byOccasion.date
    ? `Date ideas and things to do in ${city.name}`
    : `Things to do in ${city.name}`
  const description = `${n} hand-planned outings in ${city.name}: dates, plans with friends, solo days and family outings, each with timings, real places and a map.`
  const body = `
<h1>${esc(lead)}</h1>
<p class="lede">${description}</p>
${sections}
<a class="cta" href="/?city=${city.key}" data-umami-event="guide_build_own_tapped">Plan your own in 30 seconds →</a>
<p class="cities">Also: ${elsewhere}</p>`

  return pageShell({
    title: withBrand(`${lead}: ${n} ready-made plans`),
    description,
    canonical: `${BASE_URL}/guides/${city.key}/`,
    body,
  })
}

function hubPage(cities) {
  const names = listCities(cities.map((c) => c.city.name))
  const sections = cities
    .map(
      ({ city, entries }) => `
<h2 class="city"><a href="/guides/${city.key}/">${esc(city.name)}</a></h2>
${entries.map(questCard).join('\n')}`,
    )
    .join('\n')

  const description = `Hand-planned outings in ${names}: dates, plans with friends, solo days and family outings, each with timings, real places and a map.`
  const body = `
<h1>Ready-made plans for a date or a day out</h1>
<p class="lede">${description} Somewhere else? MoodyEat builds a plan around wherever you are.</p>
${sections}
<a class="cta" href="/" data-umami-event="guide_build_own_tapped">Plan your own in 30 seconds →</a>`

  return pageShell({
    title: withBrand(`Date ideas and things to do in ${names}`),
    description,
    canonical: `${BASE_URL}/guides/`,
    body,
  })
}

function redirectPage(target) {
  // A static stand-in for a 301: search engines follow an instant refresh,
  // and the canonical tells them which address to keep.
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>This guide has moved | MoodyEat</title>
<link rel="canonical" href="${BASE_URL}${target}">
<meta http-equiv="refresh" content="0; url=${target}">
</head>
<body><p>This guide has moved: <a href="${target}">${target}</a></p></body>
</html>`
}

function writePage(path, html) {
  const dir = join(DIST, ...path.split('/').filter(Boolean))
  mkdirSync(dir, { recursive: true })
  writeFileSync(join(dir, 'index.html'), html)
}

// ── Generate ──────────────────────────────────────────────────────────────────

const cities = snapshot.cities.map((city) => ({
  city,
  entries: city.quests.map((quest) => {
    const slug = slugify(quest.title)
    return { quest, city, slug, path: `/guides/${city.key}/${slug}/` }
  }),
}))

const written = new Set(['/guides/'])

for (const { city, entries } of cities) {
  for (const entry of entries) {
    writePage(entry.path, guidePage(entry, entries.filter((e) => e !== entry)))
    written.add(entry.path)
  }
  const others = cities.map((c) => c.city).filter((c) => c.key !== city.key)
  writePage(`/guides/${city.key}/`, cityHubPage(city, entries, others))
  written.add(`/guides/${city.key}/`)
}

writePage('/guides/', hubPage(cities))

for (const [oldSlug, target] of Object.entries(LEGACY_REDIRECTS)) {
  const to = `/guides/${target}/`
  if (!written.has(to)) {
    // A quest was renamed or removed: point the old address somewhere real.
    throw new Error(`LEGACY_REDIRECTS: "${oldSlug}" forwards to ${to}, which is not a page.`)
  }
  writePage(`/guides/${oldSlug}/`, redirectPage(to))
}

const urls = [`${BASE_URL}/`, `${BASE_URL}/create`, ...[...written].map((p) => `${BASE_URL}${p}`)]
writeFileSync(
  join(DIST, 'sitemap.xml'),
  `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.map((u) => `  <url><loc>${u}</loc></url>`).join('\n')}
</urlset>
`,
)
writeFileSync(
  join(DIST, 'robots.txt'),
  `User-agent: *
Allow: /

Sitemap: ${BASE_URL}/sitemap.xml
`,
)

const guideCount = cities.reduce((n, c) => n + c.entries.length, 0)
console.log(
  `guides: ${guideCount} pages across ${cities.length} cities + hubs, ` +
    `${Object.keys(LEGACY_REDIRECTS).length} redirects, sitemap.xml, robots.txt`,
)
