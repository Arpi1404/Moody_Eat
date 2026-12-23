// The seasonal look: whether the site is dressed for Christmas. Developers
// decide, not visitors. What it looks like is in src/season.css.

export type SeasonName = 'christmas'

/** The colour of the backdrop behind the home page's hero. */
export type SeasonTone = 'pine' | 'berry' | 'cocoa'

export type SeasonConfig = {
  name: SeasonName
  tone: SeasonTone
  /** `YYYY-MM-DD`, in the visitor's own time. Both days are included. */
  firstDay: string
  lastDay: string
}

// THE SWITCH. Set to null to turn the look off. Left on, it ends by itself:
// after lastDay the site is plain again, and before firstDay it is plain too.
// VITE_SEASON (see .env.example) overrides it for one build, and
// ?season=christmas or ?season=off in the address for one browser tab
// (?season=default goes back to normal). `tone` picks the colours, and
// ?tone=pine, berry or cocoa tries another in one tab (?tone=default undoes it).
export const SEASON: SeasonConfig | null = {
  name: 'christmas',
  tone: 'cocoa',
  firstDay: '2026-12-01',
  lastDay: '2027-01-01',
}

const PREVIEW_KEY = 'moodyeat:season_preview'
const TONE_KEY = 'moodyeat:season_tone'
const TONES: readonly string[] = ['pine', 'berry', 'cocoa'] satisfies SeasonTone[]

function isTone(value: unknown): value is SeasonTone {
  return typeof value === 'string' && TONES.includes(value)
}

export function resolveSeason({
  today,
  envValue,
  preview,
  config,
}: {
  today: string
  envValue?: string | null
  preview?: string | null
  config: SeasonConfig | null
}): SeasonName | null {
  for (const forced of [preview, envValue]) {
    if (forced === 'christmas') return 'christmas'
    if (forced === 'off') return null
  }
  if (!config) return null
  return today >= config.firstDay && today <= config.lastDay ? config.name : null
}

export function resolveTone({
  preview,
  config,
}: {
  preview?: string | null
  config: SeasonConfig | null
}): SeasonTone {
  if (isTone(preview)) return preview
  return config?.tone ?? 'pine'
}

function localDay(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}

/** A choice made in the address (?name=value), remembered for this tab. A value
 * that is not on the list forgets it. */
function readChoice(name: string, key: string, allowed: readonly string[]): string | null {
  let asked: string | null = null
  try {
    asked = new URLSearchParams(window.location.search).get(name)
    if (asked === null) return window.sessionStorage.getItem(key)
    if (allowed.includes(asked)) window.sessionStorage.setItem(key, asked)
    else window.sessionStorage.removeItem(key)
  } catch {
    // No storage (some private modes): the address still counts on this load.
  }
  return asked
}

export function currentSeason(): SeasonName | null {
  try {
    return resolveSeason({
      today: localDay(new Date()),
      envValue: import.meta.env.VITE_SEASON as string | undefined,
      preview: readChoice('season', PREVIEW_KEY, ['christmas', 'off']),
      config: SEASON,
    })
  } catch {
    return null
  }
}

let applied: SeasonName | null = null

/** Run once, before the first render, so the page never changes under you. */
export function applySeason(): SeasonName | null {
  applied = currentSeason()
  // Read even with the look off, so ?tone= is remembered either way.
  const tone = resolveTone({
    preview: readChoice('tone', TONE_KEY, TONES),
    config: SEASON,
  })
  const { dataset } = document.documentElement
  if (applied) {
    dataset.season = applied
    dataset.seasonTone = tone
  } else {
    delete dataset.season
    delete dataset.seasonTone
  }
  return applied
}

/** What applySeason decided. */
export function activeSeason(): SeasonName | null {
  return applied
}
