// The quests on the cards: an idea for an outing with a rule to play by.
//
// The server finds the places (backend/quest_cards.py) and marks each stop with
// the key of its move. Everything a visitor reads about them is here, so a link
// can never make our page say something we did not write.
//
// Two people and a group are told different things. No words here name a meal:
// the same move is lunch at noon and dinner at eight. Nor a city or a currency.
//
// Pure functions of a clock, so `npm test` can check them.

import type { CardKey, Occasion, Quest, Stop, StopMove } from '../types/quest'
import { BUDGET_OPTIONS, type Budget, usualStart } from './planOptions'
import { type Start, dayLabel, keepStartValid, timeChoices, timeLabel } from './startTime'

/** "The person on your left" means nothing to two people. */
interface Words {
  two: string
  group: string
}

export interface CardInfo {
  key: CardKey
  number: number
  title: string
  /** The title as it stands on the card, in two lines. */
  name: readonly [string, string]
  /** The rule as printed on the card, line by line. It does not know who is
   * playing. */
  printed: string
  rule: Words
  cost: string
  /** Broken hearts out of five. */
  damage: number
  /** Its picture, 860 by 508, what is behind that while it loads, and the dark
   * colour of its frame. */
  art: string
  tint: string
  deep: string
  /** The first thing the server looks for, while the visitor waits. */
  lookingFor: string | null
  /** When it is usually played: from this time, today while it can still be
   * started by `until`, else on the next day. */
  usual: string
  until: string
  /** A weekday it is not offered on by itself: 1 is Monday. */
  notOn?: number
  /** What it is about is mostly shut from this time on, so a later start
   * chosen for another card is not kept for this one. */
  shutBy?: string
}

/** In the order they are dealt. The first can be played anywhere, and is the
 * one everybody sees. */
export const CARDS: readonly CardInfo[] = [
  {
    key: 'blind_order',
    number: 1,
    title: 'The Blind Order',
    name: ['The Blind', 'Order'],
    printed: 'Everyone orders for the person\non their left. No hints.\nNo swapping.',
    rule: {
      two: 'You order for them, they order for you. No hints. No swapping.',
      group: 'Everyone orders for the person on their left. No hints. No swapping.',
    },
    cost: 'be kind',
    damage: 3,
    art: '/cards/blind-order.webp',
    tint: '#f6b443',
    deep: '#7a2610',
    lookingFor: null,
    usual: '18:00',
    until: '20:30',
  },
  {
    key: 'one_book_each',
    number: 2,
    title: 'One Book Each',
    name: ['One Book', 'Each'],
    printed: 'One bookshop, 20 minutes.\nPick a book for each other.\nNo asking, no hints.',
    rule: {
      two: 'You each pick a book for the other. No asking, no hints.',
      group: 'Everyone picks a book for the person on their left. No asking, no hints.',
    },
    cost: 'a book',
    damage: 2,
    art: '/cards/one-book-each.webp',
    tint: '#ffb4c0',
    deep: '#4a1537',
    lookingFor: 'a good bookshop',
    usual: '18:00',
    // Bookshops shut before restaurants do.
    until: '19:00',
    shutBy: '20:30',
  },
  {
    key: 'loser_buys_dessert',
    number: 3,
    title: 'Loser Buys Dessert',
    name: ['Loser Buys', 'Dessert'],
    printed: 'Bowling, pool, an arcade.\nAnything with a score.\nLast place buys dessert.',
    rule: {
      two: 'Play anything with a score. The loser buys dessert.',
      group: 'Play anything with a score. Last place buys dessert for everyone.',
    },
    cost: 'ask the loser',
    damage: 5,
    art: '/cards/loser-buys-dessert.webp',
    tint: '#8caef9',
    deep: '#14256f',
    lookingFor: 'somewhere to play',
    usual: '18:00',
    until: '20:00',
  },
  {
    key: 'fake_museum_tour',
    number: 4,
    title: 'The Fake Museum Tour',
    name: ['The Fake', 'Museum Tour'],
    printed: 'Take turns being the guide.\nEvery piece needs a story.\nNothing you say can be true.',
    rule: {
      two: 'Take turns being the guide. Every piece needs a story, and nothing you say can be true.',
      group: 'Take turns being the guide. Every piece needs a story, and nothing you say can be true.',
    },
    cost: 'a ticket',
    damage: 1,
    art: '/cards/fake-museum-tour.webp',
    tint: '#8b2b32',
    deep: '#2f4426',
    lookingFor: 'a museum or gallery',
    // Museums shut at five or six, and many are shut on Mondays.
    usual: '11:00',
    until: '14:30',
    notOn: 1,
    shutBy: '17:00',
  },
]

/** The card behind a key read from a link or from storage, which may be
 * anything. */
export function cardOf(key: string | null | undefined): CardInfo | null {
  return CARDS.find((card) => card.key === key) ?? null
}

const same = (words: string): Words => ({ two: words, group: words })

const MOVES: Record<StopMove, Words> = {
  order_drinks: {
    two: "Order each other's drink. Don't ask what they want.",
    group: 'Order a drink for the person on your left. No hints.',
  },
  order_meal: {
    two: 'Order the whole meal for each other. You can ask about allergies, nothing else.',
    group: 'Order the whole meal for the person on your left. You can ask about allergies, nothing else.',
  },
  worst_order_pays: {
    two: 'Agree on the worst order so far. Whoever made it pays for this one.',
    group: 'Vote for the worst order so far. Whoever made it pays for this one.',
  },
  pick_a_book: {
    two: "Agree on a price, then split up. 20 minutes to find a book they'd never pick for themselves.",
    group: 'Agree on a price, then split up. 20 minutes to find a book for the person on your left.',
  },
  swap_books: {
    two: 'Swap books. Read each other the first line before you order.',
    group: 'Hand over the books. Everyone reads out the first line of theirs before you order.',
  },
  two_spoons: {
    two: 'One dessert, two spoons. Now say why you picked that book.',
    group: 'Share something sweet and own up: why that book, for that person?',
  },
  play_for_it: {
    two: 'Agree what counts before you start. The loser buys dessert.',
    group: 'Agree what counts before you start. Last place buys dessert.',
  },
  play_at_the_table: same(
    'Play at the table. A board game, cards or rock paper scissors, best of five.',
  ),
  guess_the_bill: {
    two: 'Guess the bill before it comes. If the loser is closer, dessert is on the winner.',
    group: 'Guess the bill before it comes. If the loser is closest, the worst guess buys dessert instead.',
  },
  loser_pays: same('Loser pays. No splitting, no sulking.'),
  fake_tour: same(
    'Take turns being the guide, quietly. Every piece needs a story, and none of it can be true.',
  ),
  best_lie_wins: {
    two: "Agree on the best lie of the tour. Whoever told it doesn't pay for this one.",
    group: "Vote for the best lie of the tour. Whoever told it doesn't pay for this one.",
  },
  two_truths: same('Two truths and a lie, one round each. The tour was practice.'),
}

/** What some moves come back to: one of these has to have been made at an
 * earlier stop. */
const PLAYED: readonly StopMove[] = ['play_for_it', 'play_at_the_table']
const ONLY_AFTER: Partial<Record<StopMove, readonly StopMove[]>> = {
  worst_order_pays: ['order_drinks', 'order_meal'],
  swap_books: ['pick_a_book'],
  two_spoons: ['pick_a_book'],
  guess_the_bill: PLAYED,
  loser_pays: PLAYED,
  best_lie_wins: ['fake_tour'],
  two_truths: ['fake_tour'],
}

/** An occasion is who you are with: a date is two people, the rest more. */
const wordsFor = (words: Words, occasion: Occasion): string =>
  occasion === 'date' ? words.two : words.group

type Played = Pick<Quest, 'occasion'> & { stops: readonly Pick<Stop, 'move'>[] }

/** What there is to do at the stop at `index`, or null when there is nothing:
 * nobody can swap books once the bookshop was taken out, or put after it. */
export function moveText({ occasion, stops }: Played, index: number): string | null {
  const move = stops[index]?.move
  if (!move || !Object.prototype.hasOwnProperty.call(MOVES, move)) return null
  const first = ONLY_AFTER[move]
  const before = stops.slice(0, index)
  if (first && !before.some((stop) => stop.move && first.includes(stop.move))) return null
  return wordsFor(MOVES[move], occasion)
}

/** What a stop's own line still adds next to its move: that it is some way
 * off, or that a court has to be booked. */
export function alsoWorthKnowing(line: string): string | null {
  const note = line
    .replace(/\.$/, '')
    .split(', ')
    .find((part) => /^(about \d+ km from .|call ahead to book a court$)/i.test(part))
  return note ? `${note[0].toUpperCase()}${note.slice(1)}.` : null
}

/** The rule of the card a quest was made from, or null when it was not, or
 * when its stops were changed until nothing in it is played any more. */
export function ruleText(quest: Played & Pick<Quest, 'card'>): string | null {
  const card = cardOf(quest.card)
  const played = quest.stops.some((_, index) => moveText(quest, index) !== null)
  return card && played ? wordsFor(card.rule, quest.occasion) : null
}

/** The rule as it is told to those who are playing. */
export const cardRule = (card: CardInfo, occasion: Occasion): string =>
  wordsFor(card.rule, occasion)

/** Why a card cannot be played: nothing of the kind around there, or only at
 * other hours. The server's codes (CardNotPlayable in backend/quest_cards.py). */
export type CardProblem = 'card_not_here' | 'card_shut_then'

export class CardNotPlayableError extends Error {
  readonly problem: CardProblem

  constructor(message: string, problem: CardProblem) {
    super(message)
    this.name = 'CardNotPlayableError'
    this.problem = problem
  }
}

export const isCardProblem = (code: unknown): code is CardProblem =>
  code === 'card_not_here' || code === 'card_shut_then'

/** Who a card can be played with. Not alone. */
export const COMPANY = [
  { value: 'date', label: 'Two of us' },
  { value: 'friends', label: 'A group' },
] as const satisfies readonly { value: Occasion; label: string }[]

export type Company = (typeof COMPANY)[number]['value']

/** What a card's question leaves as it is: "Tomorrow, 6 pm", "Two of us", "Mid
 * budget". */
export function settled(now: Date, start: Start, occasion: Occasion, budget: Budget): string[] {
  const who = COMPANY.find((company) => company.value === occasion) ?? COMPANY[0]
  const cost = BUDGET_OPTIONS.find((option) => option.value === budget) ?? BUDGET_OPTIONS[0]
  return [
    `${dayLabel(now, start.offset)}, ${timeLabel(start.time)}`,
    who.label,
    `${cost.label} budget`,
  ]
}

/** Who a quest made from a card is for, in place of its occasion: a card is
 * not a Date or a Friends plan. Null on any other quest. */
export function companyOf(quest: Pick<Quest, 'occasion' | 'card'>): string | null {
  if (!cardOf(quest.card)) return null
  return quest.occasion === 'date' ? 'For two' : 'For a group'
}

const isOffOn = (now: Date, card: CardInfo, offset: number): boolean =>
  new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset).getDay() === card.notOn

/** A card's usual time on that day, or the next half hour while that is not
 * too late for it. */
function usualOn(now: Date, card: CardInfo, offset: number): Start | null {
  if (isOffOn(now, card, offset)) return null
  const time = timeChoices(now, offset).find((choice) => choice >= card.usual)
  return time && time <= card.until ? { offset, time } : null
}

/** The start a card is offered with: today if it still can be, else on the
 * next day it can be played. */
export function usualCardStart(now: Date, card: CardInfo): Start {
  for (let offset = 0; ; offset += 1) {
    const start = usualOn(now, card, offset)
    if (start) return start
  }
}

/** The start on show for a card: as chosen on it, or else its usual one. One
 * chosen before, for something else, counts as far as it makes sense here: a
 * museum is shut when dinner begins, but the day may do. */
export function cardStart(
  now: Date,
  card: CardInfo,
  chosen: Start | null,
  chosenOn: CardKey | null,
): Start {
  if (!chosen) return usualCardStart(now, card)
  // One that has passed since moves on first.
  const start = keepStartValid(now, chosen)
  if (chosenOn === card.key) return start
  const shut = card.shutBy !== undefined && start.time >= card.shutBy
  if (!shut && !isOffOn(now, card, start.offset)) return start
  return usualOn(now, card, start.offset) ?? usualCardStart(now, card)
}

/** One chosen on a card, for a quest of their own: the day stays, the time was
 * the card's. */
export function startOffCard(
  now: Date,
  occasion: Occasion,
  chosen: Start | null,
  chosenOn: CardKey | null,
): Start | null {
  return chosen && chosenOn ? usualStart(now, occasion, chosen.offset) : chosen
}
