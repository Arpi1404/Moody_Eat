// A group vote (/v/<code>): two or three plans, each friend taps one, the one
// with the most votes becomes the plan. Here are its words, its times and the
// plans that go in. Pure functions of a clock, so `npm test` can check them.
//
// The chat preview asks the same question from its own copy of dayName and
// voteQuestion in api/quest-og.js: change one, change both.

import type { Quest, Stop } from '../types/quest'
import { budgetLabel, questPriceLabel } from './budget'
import { shortStopName } from './catalogue'
import { withoutLinks } from './creatorText'
import { stopKind } from './gift'
import { cardOf } from './questCards'
import { samePlan } from './questStorage'
import {
  isoDay,
  questDayLabel,
  shownTimes,
  specialDay,
  timeLabel,
  toHhmm,
  toMinutes,
} from './startTime'

export const MAX_PLANS = 3
/** As in backend/vote_routes.py. */
export const VOTER_NAME_MAX = 24

export type VoteResult = {
  votes: number
  /** Everyone else who gave a name, the first to vote first. */
  names: string[]
}

/** A vote as the server shows it to this browser. */
export type VoteState = {
  code: string
  /** The day all its plans are for, or null when they do not agree on one. */
  day: string | null
  closes_at: string
  closed: boolean
  /** Its maker ended it, rather than the clock. */
  ended_early: boolean
  /** Which plan won. Null while it is open, and when none can be opened. */
  winner: number | null
  votes: number
  /** Which plan this browser voted for. */
  mine: number | null
  my_name: string
  /** This browser made the vote. */
  maker: boolean
  /** Per plan. Null until this browser has voted or the vote is over. */
  results: VoteResult[] | null
}

export type VotePlan = {
  /** The plan's own page is /q/<id>. */
  id: string
  /** Null once the plan has been taken down. */
  quest: Quest | null
}

export type Vote = VoteState & { plans: VotePlan[] }

/** Pages that are a vote and nothing else: no nav, footer or snow. */
export const isVotePath = (pathname: string): boolean => /^\/v\//.test(pathname)

// ── Days and times ───────────────────────────────────────────────────────────

const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const DAY_MS = 86_400_000
const MINUTE_MS = 60_000

function dateOf(iso: string | null | undefined): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso ?? '')
  return match ? new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])) : null
}

/** "Friday", "New Year's Eve", or "Fri 8 Jan" when it is over six days away.
 * Never "today": the link is read on other days too. */
export function dayName(iso: string | null | undefined, now: Date): string | null {
  const day = dateOf(iso)
  if (!day) return null
  const special = specialDay(day.getMonth() + 1, day.getDate())
  if (special) return special
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const away = Math.abs(Math.round((day.getTime() - today.getTime()) / DAY_MS))
  const weekday = WEEKDAYS[day.getDay()]
  return away <= 6
    ? weekday
    : `${weekday.slice(0, 3)} ${day.getDate()} ${MONTHS[day.getMonth()]}`
}

export function voteQuestion(day: string | null, now: Date): string {
  const name = dayName(day, now)
  return name ? `${name}: which one?` : 'Which one?'
}

export function voteAnswer(day: string | null, now: Date): string {
  const name = dayName(day, now)
  return name ? `${name}: this one.` : 'This one.'
}

const clockOf = (at: Date): string => timeLabel(toHhmm(at.getHours() * 60 + at.getMinutes()))

/** "4 pm", "4 pm tomorrow", "4 pm on Friday". */
export function closingLabel(closesAt: Date, now: Date): string {
  const day = isoDay(closesAt, 0)
  const clock = clockOf(closesAt)
  if (day === isoDay(now, 0)) return clock
  if (day === isoDay(now, 1)) return `${clock} tomorrow`
  return `${clock} on ${dayName(day, now)}`
}

/** When a stop starts, as its own plan shows it. */
export const stopTime = (stop: Stop): string => timeLabel(shownTimes(stop).start)

/** When a plan with a day starts, by this device's clock. */
function startsAt(quest: Quest): Date | null {
  const day = dateOf(quest.outing_date)
  const first = quest.stops[0]?.time_block_start
  if (!day || !first) return null
  return new Date(day.getTime() + toMinutes(first) * MINUTE_MS)
}

/** When a new vote closes. A day from now is long enough for a group to look
 * and short enough to matter, but it has to be over two hours before the first
 * plan starts. With less time left than that, it runs for half of it. */
export function closingTime(quests: Quest[], now: Date): Date {
  const starts = quests
    .map(startsAt)
    .filter((at): at is Date => at !== null && at > now)
    .map((at) => (at.getTime() - now.getTime()) / MINUTE_MS)
  const left = Math.min(...starts)
  const before = left - 120 >= 30 ? left - 120 : left / 2
  const open = Math.max(15, Math.min(24 * 60, before))
  // A time people can say: to the half hour, or to five minutes on a short one.
  const step = open >= 180 ? 30 : 5
  const at = new Date(now.getTime() + open * MINUTE_MS)
  at.setMinutes(Math.floor(at.getMinutes() / step) * step, 0, 0)
  return at
}

// ── A plan on a card ─────────────────────────────────────────────────────────

/** "6:30 pm", or "Fri 25 Dec, 6:30 pm" where the heading names no day. */
export function startLabel(quest: Quest, day: string | null, now: Date): string {
  const time = stopTime(quest.stops[0])
  const own = day ? null : questDayLabel(quest.outing_date, now)
  return own ? `${own}, ${time}` : time
}

/** "≈₹1,200–2,000 each", "Free", or "₹₹ Mid" for a plan with no prices. */
export function priceEach(quest: Quest): string {
  const range = questPriceLabel(quest)
  if (!range) return budgetLabel(quest)
  return range === 'Free' ? range : `${range} each`
}

/** The page for one plan of a vote, with a way back to the vote. */
export const planLink = (code: string, id: string) => ({
  to: `/q/${id}`,
  state: { from: `/v/${code}`, fromLabel: 'Vote', direct: true },
})

// ── Votes ────────────────────────────────────────────────────────────────────

export const votesText = (votes: number): string =>
  votes === 0 ? 'No votes' : `${votes} vote${votes === 1 ? '' : 's'}`

/** The vote as it will be once the server has this choice: a tap shows at
 * once, and is taken back only if the server says no. */
export function withMyVote<V extends VoteState>(vote: V, choice: number): V {
  if (vote.mine === choice) return vote
  return {
    ...vote,
    mine: choice,
    votes: vote.votes + (vote.mine === null ? 1 : 0),
    results:
      vote.results?.map((result, index) => ({
        ...result,
        votes: result.votes + Number(index === choice) - Number(index === vote.mine),
      })) ?? null,
  }
}

export type Face = { text: string; tone: number | 'you' }

/** The little circles under a plan: "You", then the first letters of others. */
export function faces(result: VoteResult, mine: boolean, max: number): Face[] {
  const others = result.names.map((name): Face => {
    const letter = [...name][0]
    return { text: letter.toUpperCase(), tone: letter.codePointAt(0)! % 4 }
  })
  return [...(mine ? [{ text: 'You', tone: 'you' } as Face] : []), ...others].slice(0, max)
}

/** Who voted for a plan, for a screen reader: "3 votes: you, Ravi and 1 more". */
export function whoVoted(result: VoteResult, mine: boolean): string {
  if (result.votes === 0) return 'No votes yet'
  const known = [...(mine ? ['you'] : []), ...result.names]
  const rest = result.votes - known.length
  if (known.length === 0) return votesText(result.votes)
  const all = rest > 0 ? [...known, `${rest} more`] : known
  const list = all.length === 1 ? all[0] : `${all.slice(0, -1).join(', ')} and ${all[all.length - 1]}`
  return `${votesText(result.votes)}: ${list}`
}

/** Why this plan and not another, in one line. `byVotes` is false when its
 * maker went with a plan that was not ahead. */
export function whyThisOne(vote: VoteState): { text: string; byVotes: boolean } {
  const { winner, results, votes } = vote
  if (winner === null || !results) return { text: '', byVotes: false }
  const got = results[winner].votes
  const best = Math.max(...results.map((result) => result.votes))
  if (vote.ended_early && (got < best || votes === 0)) {
    return {
      text: vote.maker ? 'You went with this one' : 'Picked by the person who sent it',
      byVotes: false,
    }
  }
  let text = `${got} of ${votes} picked it`
  if (votes === 0) {
    text = "Nobody voted, so it's the first one"
  } else if (!vote.ended_early && results.filter((result) => result.votes === got).length > 1) {
    text = 'It was a tie. This one got there first'
  } else if (got === votes) {
    text = votes === 1 ? 'The only vote' : `All ${votes} picked it`
  }
  return { text, byVotes: true }
}

/** The plan ahead right now, for its maker to go with. The first one until
 * somebody votes. */
export function leading(vote: Vote): number {
  const open = vote.plans.flatMap((plan, index) => (plan.quest ? [index] : []))
  const votes = (index: number) => vote.results?.[index].votes ?? 0
  return open.reduce((best, index) => (votes(index) > votes(best) ? index : best), open[0] ?? 0)
}

// ── Which plans go in ────────────────────────────────────────────────────────

/** Enough of a plan to draw a card from. */
export function isWhole(quest: unknown): quest is Quest {
  const stops = (quest as Quest | null)?.stops
  return (
    Array.isArray(stops) &&
    stops.length > 0 &&
    typeof (quest as Quest).title === 'string' &&
    stops.every(
      (stop) =>
        typeof stop?.place?.name === 'string' &&
        [stop.time_block_start, stop.time_block_end].every((time) => /^\d{2}:\d{2}/.test(time ?? '')),
    )
  )
}

const FAR_KM = 60

/** Whether two plans begin in the same city, roughly. */
function near(a: Quest, b: Quest): boolean {
  const [from, to] = [a.stops[0].place, b.stops[0].place]
  const north = (from.lat - to.lat) * 111
  const east = (from.lng - to.lng) * 111 * Math.cos((from.lat * Math.PI) / 180)
  return Math.hypot(north, east) <= FAR_KM
}

/** What else this browser has to put next to a plan: saved plans first, then
 * the ones built or opened here, each newest first. Plans in another city go
 * last: they are seldom what a group is choosing from. */
export function otherPlans(quest: Quest, saved: Quest[], kept: Quest[]): Quest[] {
  const found: Quest[] = []
  const madeAt = (plan: Quest) => String(plan.created_at ?? '')
  const newestFirst = kept.filter(isWhole).sort((a, b) => madeAt(b).localeCompare(madeAt(a)))
  for (const plan of [...saved.filter(isWhole), ...newestFirst]) {
    if (plan.id === quest.id || samePlan(plan, quest)) continue
    if (found.some((other) => other.id === plan.id || samePlan(plan, other))) continue
    found.push(plan)
  }
  return [
    ...found.filter((plan) => near(plan, quest)),
    ...found.filter((plan) => !near(plan, quest)),
  ]
}

/** Which of a city's ready-made plans can go next to the ones there already:
 * those for the same occasion first, and none made for one person. */
export function readyMade(plans: Quest[], ofCity: Quest[]): Quest[] {
  const found = ofCity.filter(
    (quest) =>
      isWhole(quest) &&
      quest.occasion !== 'solo' &&
      !plans.some((plan) => plan.id === quest.id || samePlan(plan, quest)),
  )
  const same = (quest: Quest) => quest.occasion === plans[0].occasion
  return [...found.filter(same), ...found.filter((quest) => !same(quest))]
}

/** What a stop is for, or nothing when that is as vague as "something to do". */
function clearKind(stop: Stop): string {
  const kind = stopKind(stop)
  return kind.startsWith('Something to ') ? '' : kind
}

/** What a plan is made of: "Bowling, dinner, then drinks". Empty when that
 * would say too little. */
function inKinds(quest: Quest): string {
  const kinds = quest.stops.map(clearKind)
  if (kinds.includes('') || new Set(kinds).size < kinds.length) return ''
  const words = kinds.map((kind, index) => (index === 0 ? kind : kind.toLowerCase()))
  const last = words.pop()!
  return words.length === 0 ? last : `${words.join(', ')}, then ${last}`
}

const sameWords = (a: string, b: string): boolean =>
  a.trim().toLowerCase() === b.trim().toLowerCase()

/** A name that tells a plan from others with the same title, as all those
 * built one after another for one evening have: what it is made of, or else
 * "Dinner at" the first place that only it goes to. One made from a card is
 * still called what the card is. */
function ownName(plan: Quest, twins: Quest[], number: number): string {
  const card = cardOf(plan.card)
  const kinds = card ? '' : inKinds(plan)
  if (kinds && !twins.some((twin) => inKinds(twin) === kinds)) return kinds
  const theirs = twins.flatMap((twin) => twin.stops.map((stop) => stop.place.name))
  const own = plan.stops.find((stop) => !theirs.includes(stop.place.name))
  if (!own) return `${plan.title} (${number})`
  const place = shortStopName(own.place.name)
  const kind = card ? card.title : clearKind(own)
  return kind ? `${kind} at ${place}` : place
}

/** The plans as the group gets them: no day that has gone by, and no two with
 * the same title. */
export function forVote(plans: Quest[], now: Date): Quest[] {
  return plans.map((plan, index) => {
    const start = startsAt(plan)
    const twins = plans.filter((other) => other !== plan && sameWords(other.title, plan.title))
    return {
      ...plan,
      ...(start && start > now ? {} : { outing_date: undefined, start_note: undefined }),
      ...(twins.length > 0 ? { title: ownName(plan, twins, index + 1) } : {}),
    }
  })
}

/** The one day these plans are for, or null. The server works out the same. */
export function sharedDay(plans: Quest[]): string | null {
  const days = new Set(plans.map((plan) => plan.outing_date).filter(Boolean))
  return days.size === 1 ? ([...days][0] ?? null) : null
}

// ── Messages ─────────────────────────────────────────────────────────────────

/** What goes to the group. Never "tomorrow": it may be read a day later. */
export function inviteMessage(day: string | null, closesAt: Date, url: string, now: Date): string {
  const last = isoDay(closesAt, 0)
  const until = `${clockOf(closesAt)} ${last === isoDay(now, 0) ? 'today' : `on ${dayName(last, now)}`}`
  return `${voteQuestion(day, now)}\nTap the one you want before ${until}: ${url}`
}

/** What the group is told once it is settled. */
export function resultMessage(vote: Vote, url: string, now: Date): string {
  const quest = vote.winner === null ? null : vote.plans[vote.winner].quest
  if (!quest) return url
  const day = dayName(vote.day ?? quest.outing_date, now)
  // Anyone can have typed the title: no links from it in chat.
  const what = `${withoutLinks(quest.title)}, ${stopTime(quest.stops[0])}`
  return `${day ? `${day}: it's` : "It's"} ${what}\nThe whole plan: ${url}`
}
