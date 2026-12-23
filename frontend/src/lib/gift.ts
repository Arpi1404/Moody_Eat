// A plan wrapped as a present: what is written on it, what travels in its
// link, and every word on the card inside. Pure functions of a clock, so
// `npm test` can check them.
//
// The names and the note live only after the "#" of the link. They must never
// reach our server, analytics, the page's title, a query string or a log.

import type { CSSProperties } from 'react'
import type { Occasion, Quest, Stop } from '../types/quest'
import { base64UrlToBytes, bytesToBase64Url } from './base64url'
import { tidyText, withoutLinks } from './creatorText'
import { isoDay, spokenDayPart, timeLabel, toHhmm, toMinutes } from './startTime'

export type GiftPaper = 'kraft' | 'midnight' | 'berry' | 'confetti'

export type GiftWrap = {
  to: string
  from: string
  note: string
  paper: GiftPaper
  surprise: boolean
}

export const GIFT_NAME_MAX = 24
export const GIFT_NOTE_MAX = 140

/** Each paper, and what it looks like in words. */
export const GIFT_PAPERS: readonly { paper: GiftPaper; label: string }[] = [
  { paper: 'kraft', label: 'Brown paper, red ribbon' },
  { paper: 'midnight', label: 'Midnight blue, gold ribbon' },
  { paper: 'berry', label: 'Berry red, cream ribbon' },
  { paper: 'confetti', label: 'Confetti, green ribbon' },
]

/** Pages that are a present and nothing else: no nav, footer or snow. */
export const isGiftPath = (pathname: string): boolean => /^\/(g\/|gift\/?$)/.test(pathname)

/** Counted in characters, not UTF-16 halves: an emoji is never cut in two. */
export function cutText(text: string, max: number): string {
  return [...text].slice(0, max).join('')
}

function words(value: unknown, max: number): string {
  if (typeof value !== 'string') return ''
  // Half an emoji on its own would break the WhatsApp link made from it.
  const whole = value.replace(/\p{Cs}/gu, '')
  return tidyText(cutText(withoutLinks(tidyText(whole)), max))
}

/** Whatever was typed, or found in a link, as something safe to show. */
export function cleanWrap(raw: unknown): GiftWrap {
  const given = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>
  return {
    to: words(given.to, GIFT_NAME_MAX),
    from: words(given.from, GIFT_NAME_MAX),
    note: words(given.note, GIFT_NOTE_MAX),
    paper: GIFT_PAPERS.find((p) => p.paper === given.paper)?.paper ?? 'kraft',
    surprise: given.surprise === true,
  }
}

export function encodeWrap(wrap: GiftWrap): string {
  const short = {
    t: wrap.to || undefined,
    f: wrap.from || undefined,
    n: wrap.note || undefined,
    p: wrap.paper,
    s: wrap.surprise ? 1 : undefined,
  }
  return bytesToBase64Url(new TextEncoder().encode(JSON.stringify(short)))
}

/** A broken or missing payload is a present with nothing written on it. */
export function decodeWrap(payload: string | null | undefined): GiftWrap {
  try {
    const text = new TextDecoder().decode(base64UrlToBytes(payload ?? ''))
    const short = JSON.parse(text) as Record<string, unknown>
    return cleanWrap({
      to: short.t,
      from: short.f,
      note: short.n,
      paper: short.p,
      surprise: short.s === 1,
    })
  } catch {
    return cleanWrap(null)
  }
}

/** What goes after the "#" of a present's link: `w=…`, with `s=1` before it
 * for a surprise. A chat can cut a long link short. The names are lost then,
 * but the plan must stay hidden. */
export function giftHash(wrap: GiftWrap): string {
  return `#${wrap.surprise ? 's=1&' : ''}w=${encodeWrap(wrap)}`
}

/** What giftHash wrote, with `&q=…` when the link carries the plan itself. */
export function giftFromHash(hash: string): { wrap: GiftWrap; questPayload: string | null } {
  const parts = hash.replace(/^#/, '').split('&')
  const value = (name: string) =>
    parts.find((part) => part.startsWith(`${name}=`))?.slice(name.length + 1) || null
  const wrap = decodeWrap(value('w'))
  return {
    wrap: value('s') === '1' ? { ...wrap, surprise: true } : wrap,
    questPayload: value('q'),
  }
}

/** A place in the queue of things that rise out of the paper (gift.css). */
export const rise = (i: number) => ({ '--i': i }) as CSSProperties

// ── The card inside ──────────────────────────────────────────────────────────

const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
]

function outingDay(quest: Quest): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(quest.outing_date ?? '')
  if (!match) return null
  return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
}

/** Whole days from the device's today to the outing: negative when past. */
function daysAhead(day: Date, now: Date): number {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  return Math.round((day.getTime() - today.getTime()) / 86_400_000)
}

const startOf = (quest: Quest): string => quest.stops[0]?.time_block_start ?? '19:00'

/** "24 December", or "Thursday 24 December". */
function writtenDate(day: Date, withWeekday: boolean): string {
  const date = `${day.getDate()} ${MONTHS[day.getMonth()]}`
  return withWeekday ? `${WEEKDAYS[day.getDay()]} ${date}` : date
}

const HOLIDAY_HEADLINES: Record<string, string> = {
  '12-24': 'Christmas Eve is sorted.',
  '12-25': 'Christmas is sorted.',
  '12-31': "New Year's Eve is sorted.",
}

function headline(quest: Quest, now: Date): { text: string; namesDay: boolean } {
  const start = startOf(quest)
  const day = outingDay(quest)
  if (day) {
    const ahead = daysAhead(day, now)
    const holiday = HOLIDAY_HEADLINES[(quest.outing_date ?? '').slice(5)]
    if (holiday && ahead >= 0) return { text: holiday, namesDay: true }
    if (ahead === 0) {
      const text = toMinutes(start) >= 17 * 60 ? "Tonight's sorted." : "Today's sorted."
      return { text, namesDay: false }
    }
    if (ahead === 1) return { text: "Tomorrow's sorted.", namesDay: false }
    if (ahead >= 2 && ahead <= 6) {
      return { text: `${WEEKDAYS[day.getDay()]}'s sorted.`, namesDay: true }
    }
  }
  const part = spokenDayPart(start)
  const what = part === 'morning' ? 'morning' : part === 'afternoon' ? 'day' : 'evening'
  return { text: `Your ${what}'s sorted.`, namesDay: false }
}

function readyBy(start: string): string {
  const minutes = toMinutes(start)
  const hour = Math.floor(minutes / 60) % 12 || 12
  const past = minutes % 60
  return `Be ready by ${hour}${past ? `:${String(past).padStart(2, '0')}` : ''}.`
}

/** What a stop is for, in two or three words. Empty when we cannot say. */
export function stopKind(stop: Stop): string {
  const at = toMinutes(stop.time_block_start)
  if (stop.category === 'restaurant') {
    if (at < 11 * 60 + 30) return 'Breakfast'
    if (at < 16 * 60) return 'Lunch'
    return at < 18 * 60 + 30 ? 'A bite' : 'Dinner'
  }
  if (stop.category === 'bar') return 'Drinks'
  if (stop.category === 'cafe') return at < 18 * 60 ? 'Coffee' : 'Something sweet'
  const types = stop.place.types ?? []
  if (types.includes('park')) return 'A walk'
  if (types.includes('movie_theater')) return 'A film'
  if (types.includes('bowling_alley')) return 'Bowling'
  if (stop.category === 'activity') return 'Something to do'
  if (stop.category === 'attraction') return 'Something to see'
  return ''
}

const SURPRISE_NAMES = [
  'Somewhere good',
  'Somewhere else',
  'Somewhere after that',
  'One last place',
]

export type GiftStop = { time: string; kind: string; name: string }

export type GiftWords = {
  eyebrow: string
  headline: string
  when: string
  stops: GiftStop[]
}

export function giftWords(quest: Quest, wrap: GiftWrap, now: Date): GiftWords {
  const start = startOf(quest)
  const part = spokenDayPart(start)
  const a =
    part === 'morning' ? 'A morning' : part === 'afternoon' ? 'An afternoon' : 'An evening'
  const day = outingDay(quest)
  const top = headline(quest, now)
  const from = `from ${timeLabel(start)}`

  let when: string
  if (wrap.surprise) {
    const secret = 'The places are a surprise.'
    when = day ? `${writtenDate(day, true)}. ${secret}` : secret
  } else {
    when = day
      ? `${writtenDate(day, !top.namesDay)}, ${from}`
      : `F${from.slice(1)}`
  }

  return {
    eyebrow: `${a} for ${wrap.to || 'you'}`,
    headline: wrap.surprise ? readyBy(start) : top.text,
    when,
    stops: quest.stops.map((stop, index) => {
      // "8:38 pm" reads like a train: the later stops go to the nearest five.
      const at = toMinutes(stop.time_block_start)
      const shown = index === 0 ? at : (Math.round(at / 5) * 5) % (24 * 60)
      return {
        time: timeLabel(toHhmm(shown)),
        kind: stopKind(stop),
        name: wrap.surprise
          ? SURPRISE_NAMES[Math.min(index, SURPRISE_NAMES.length - 1)]
          : stop.place.name,
      }
    }),
  }
}

// ── Choosing and sending ─────────────────────────────────────────────────────

const NOTE_IDEAS: Record<Occasion, string[]> = {
  date: ['You pick the outfit. The rest is done.', 'No phones, just us.', 'Wear the good shoes.'],
  friends: ['Cancel your plans. You have plans.', "First round's on me.", 'No backing out.'],
  family: ["You've earned a night off.", 'For once, nobody cooks.', 'All you have to do is turn up.'],
  solo: [
    "A few hours with nobody else's plans.",
    'Go. The world will manage.',
    'Leave the laptop.',
  ],
}

/** 1 to 25 December. */
export const beforeChristmas = (now: Date): boolean =>
  now.getMonth() === 11 && now.getDate() <= 25

/** December and New Year's Day: the season for brown paper. */
const holidays = (now: Date): boolean =>
  now.getMonth() === 11 || (now.getMonth() === 0 && now.getDate() === 1)

export function noteIdeas(occasion: Occasion, now: Date, outingDate?: string | null): string[] {
  const ideas = NOTE_IDEAS[occasion] ?? NOTE_IDEAS.date
  if (beforeChristmas(now)) return ['Merry Christmas. No batteries needed.', ...ideas]
  if (now.getMonth() === 11 && outingDate?.endsWith('-12-31')) {
    return ['See you on the other side of midnight.', ...ideas]
  }
  return ideas
}

export function defaultPaper(quest: Quest, now: Date): GiftPaper {
  const outing = quest.outing_date
  if (outing?.endsWith('-12-31') && outing >= isoDay(now, 0)) return 'midnight'
  if (holidays(now)) return 'kraft'
  if (quest.occasion === 'date') return 'berry'
  return quest.occasion === 'solo' ? 'midnight' : 'confetti'
}

/** The strip on the home page that leads to /gift. */
export function homeStrip(now: Date): { paper: GiftPaper; title: string; text: string } {
  const paper = holidays(now) ? 'kraft' : 'confetti'
  return beforeChristmas(now)
    ? {
        paper,
        title: 'Forgot a present?',
        text: 'Give them an evening. Plan it, wrap it, send it.',
      }
    : {
        paper,
        title: 'Give someone an evening',
        text: 'Plan it, wrap it, send it. They unwrap it on their phone.',
      }
}

/** How small the name on the tag must be, by its longest word, so that no
 * name is broken in two. */
export function nameSize(text: string): 0 | 1 | 2 {
  const longest = Math.max(...text.split(/\s+/).map((word) => [...word].length))
  if (longest > 12) return 2
  return longest > 9 || [...text].length > 22 ? 1 : 0
}

export function giftMessage(wrap: GiftWrap, url: string): string {
  const hello = wrap.to ? `${wrap.to}, this one's for you` : "This one's for you"
  return `${hello} 🎁\nTap to unwrap it: ${url}`
}

export function replyMessage(quest: Quest, _wrap: GiftWrap, now: Date): string {
  const day = outingDay(quest)
  const time = timeLabel(startOf(quest))
  // A day that has gone by is still the day they were given.
  const when = day && daysAhead(day, now) >= 0 ? `${writtenDate(day, true)}, ${time}` : time
  return `I'm in! ${when}. Thank you 🎁`
}
