// What the home page says about a catalogue quest, and which ones it shows
// first.

import type { Quest, Stop, Weekday } from '../types/quest'
import { budgetLabel, questPriceLabel } from './budget'
import { leftOutText } from './leftOut'
import {
  closedTodayLine,
  indiaDayNumber,
  indiaMinuteOfDay,
  indiaWeekday,
  notOnLine,
} from './closedDays'
import { OCCASION_LABELS } from './occasions'
import { shownTimes, timeLabel, toMinutes } from './startTime'

// ── Text ──────────────────────────────────────────────────────────────────────

/** "4h", "2h 25m", "45m". Not "2.4h": the stops under it are on the clock. */
export function durationText(minutes: number): string {
  const total = Math.max(0, Math.round(minutes))
  const hours = Math.floor(total / 60)
  const rest = total % 60
  if (hours === 0) return `${rest}m`
  return rest === 0 ? `${hours}h` : `${hours}h ${rest}m`
}

/** How long a quest takes, by the times its stops show: "3h 25m". The stored
 * length only when those cannot be read. */
export function lengthText({ stops, total_duration_minutes: stored }: Quest): string {
  const day = 24 * 60
  const shown = stops.length
    ? toMinutes(shownTimes(stops[stops.length - 1]).end) - toMinutes(shownTimes(stops[0]).start)
    : 0
  return durationText((shown + day) % day || Math.floor(stored / 5) * 5)
}

/** The price range per person when the quest has one, with what it leaves out,
 * else its budget tier. */
export function costText(quest: Quest): string {
  const range = questPriceLabel(quest)
  if (!range) return budgetLabel(quest)
  const price = range === 'Free' ? range : `${range}/person`
  const extra = leftOutText(quest)
  return extra ? `${price} ${extra}` : price
}

/** A stop's name as a one-line list shows it: without a trailing bracket that
 * spells the name out again, as in "MTR (Mavalli Tiffin Rooms)". */
export function shortStopName(name: string): string {
  return name.replace(/\s*\([^()]*\)\s*$/, '') || name
}

export function stopNames(quest: Quest): string[] {
  return quest.stops.map((stop) => shortStopName(stop.place.name))
}

/** "6 pm", "4:30 pm", or null when the quest has no readable start. */
export function startText(quest: Quest): string | null {
  return startMinute(quest) === null ? null : timeLabel(shownTimes(quest.stops[0]).start)
}

/** The stop whose photo leads the quest: the one it names, else the first. */
export function leadStop(quest: Quest): Stop | undefined {
  const ref = quest.photo_stop
  if (!ref) return quest.stops[0]
  const named = ref.place_id
    ? quest.stops.find((stop) => stop.place.provider_id === ref.place_id)
    : quest.stops[ref.stop_index]
  return named ?? quest.stops[0]
}

/** Ends a part of a spoken label with one full stop, however it ended. */
function sentence(text: string): string {
  return /[.!?]$/.test(text) ? text : `${text}.`
}

/** What a screen reader hears for a card or the preview: everything it shows,
 * in order, starting with the title. `today` is null for the preview, which only
 * ever shows a quest for a day it works on, and says which day in `when`. */
export function cardLabel(
  quest: Quest,
  today: Weekday | null,
  { withAudience = true, when = null }: { withAudience?: boolean; when?: string | null } = {},
): string {
  const shutToday = today && closedTodayLine(quest, today)
  return [
    quest.title,
    `${OCCASION_LABELS[quest.occasion] ?? 'Quest'} quest`,
    withAudience ? quest.audience_line : null,
    `Stops in order: ${stopNames(quest).join(', then ')}`,
    when,
    `${lengthText(quest)}, ${costText(quest)}`,
    shutToday,
    notOnLine(quest),
  ]
    .filter((part): part is string => Boolean(part))
    .map(sentence)
    .join(' ')
}

// ── The quests shown first ────────────────────────────────────────────────────

/** The day a quest at the top of the home page is offered for, in India. */
export type HeroDay = 'today' | 'tomorrow'
export type HeroPick = { quest: Quest; day: HeroDay }

/** A range of start times, [from, before), in minutes. */
type StartWindow = [number, number]

const at = (hour: number, minute = 0): number => hour * 60 + minute

/** When a quest should start to suit someone arriving at this time (India),
 * best first. */
function suitableStarts(arrival: number): StartWindow[] {
  const morning: StartWindow = [at(4), at(12)]
  const afternoon: StartWindow = [at(11), at(17)]
  const evening: StartWindow = [at(16), at(24)]
  const lateStart: StartWindow = [at(19), at(24)]

  if (arrival >= at(4) && arrival < at(11)) return [morning, afternoon, evening]
  if (arrival >= at(11) && arrival < at(15)) return [afternoon, evening]
  if (arrival >= at(15) && arrival < at(20)) return [evening]
  return [lateStart, evening]
}

/** The same for tomorrow: an evening first, and an early morning last. */
const TOMORROW_STARTS: StartWindow[] = [
  [at(16), at(24)],
  [at(11), at(17)],
  [at(4), at(12)],
]

function startMinute(quest: Quest): number | null {
  const match = /^(\d{1,2}):(\d{2})/.exec(quest.stops[0]?.time_block_start ?? '')
  return match ? at(Number(match[1]), Number(match[2])) : null
}

/** Keeps two neighbours from sharing an occasion where it can, by moving up the
 * nearest later quest of another one. `before` is the occasion they follow. */
function apart(quests: Quest[], before?: Quest['occasion']): Quest[] {
  const out = [...quests]
  for (let i = 0; i < out.length; i++) {
    const previous = i > 0 ? out[i - 1].occasion : before
    if (out[i].occasion !== previous) continue
    const next = out.findIndex((q, j) => j > i && q.occasion !== previous)
    if (next !== -1) out.splice(i, 0, ...out.splice(next, 1))
  }
  return out
}

/** Every quest the top of the home page can show, in the order it shows them,
 * each with the day it is offered for.
 *
 * First the ones that can still happen today: every stop is open and the start
 * has not gone by. Then, for tomorrow, the others that are open tomorrow. A
 * quest that is neither is left out; the row further down still has it.
 *
 * Within a day, those that suit the hour come first, window by window. Each
 * window is in order of id, turned by the day number: no randomness, so
 * everyone sees the same one that day and another leads the next. It is turned
 * before the ones gone by are dropped, so a pick holds until its own start. */
export function heroQuests(quests: Quest[], arrivedAt: Date): HeroPick[] {
  const minute = indiaMinuteOfDay(arrivedAt)
  const dayNumber = indiaDayNumber(arrivedAt)
  const picks: HeroPick[] = []

  const add = (day: HeroDay, on: Date, windows: StartWindow[]) => {
    const taken = new Set(picks.map((pick) => pick.quest.id))
    let left = quests
      .filter(
        (q) =>
          q.stops.length > 0 &&
          !taken.has(q.id) &&
          closedTodayLine(q, indiaWeekday(on)) === null,
      )
      .sort((a, b) => a.id.localeCompare(b.id))
    const suited: Quest[] = []
    // The last round takes whatever fits none of the windows.
    for (const [from, before] of [...windows, [-1, Infinity]]) {
      const fits = (q: Quest) => {
        const start = startMinute(q) ?? -1
        return start >= from && start < before
      }
      const group = left.filter(fits)
      left = left.filter((q) => !fits(q))
      const by = group.length ? dayNumber % group.length : 0
      suited.push(...group.slice(by), ...group.slice(0, by))
    }
    const possible =
      day === 'today' ? suited.filter((q) => (startMinute(q) ?? minute) >= minute) : suited
    picks.push(
      ...apart(possible, picks[picks.length - 1]?.quest.occasion).map((quest) => ({ quest, day })),
    )
  }

  add('today', arrivedAt, suitableStarts(minute))
  add('tomorrow', new Date(arrivedAt.getTime() + 24 * 60 * 60 * 1000), TOMORROW_STARTS)
  return picks
}

/** "Ready for tonight · starts 7 pm". The day is always said: at midnight
 * "starts 7 pm" alone reads as a plan already missed. */
export function readyLine({ quest, day }: HeroPick, joiner = ' · '): string {
  const tonight = (startMinute(quest) ?? 0) >= at(17)
  const word = day === 'tomorrow' ? 'tomorrow' : tonight ? 'tonight' : 'today'
  const start = startText(quest)
  return `Ready for ${word}${start ? `${joiner}starts ${start}` : ''}`
}

/** What stands there instead for a visitor who is somewhere else: the quest is
 * not ready for them today, and its title need not say which city it is in. */
export function exampleLine(city: string): string {
  return `An example from ${city}`
}
