import type { PlaceItem } from '../api'
import type { CostEstimate, Quest, Stop } from '../types/quest'
import { chargesInRupees, currencySign } from './country'

// One budget vocabulary everywhere: the builder pills say Cheap / Mid /
// Splurge, so every chip does too, with the marks of the place's own currency.
const BUDGET_LEVELS: Record<CostEstimate, { marks: number; word: string }> = {
  cheap: { marks: 1, word: 'Cheap' },
  mid: { marks: 2, word: 'Mid' },
  splurge: { marks: 3, word: 'Splurge' },
}

/** "₹₹ Mid", or "$$ Mid" for a quest in New York. */
export function budgetLabel(quest: {
  total_cost_estimate: CostEstimate | string
  stops: Stop[]
}): string {
  const level = BUDGET_LEVELS[quest.total_cost_estimate as CostEstimate]
  if (!level) return quest.total_cost_estimate
  return `${currencySign(quest.stops[0]?.place).repeat(level.marks)} ${level.word}`
}

/** What a visit costs per person. `max` is null when there is no upper end. */
interface Price {
  currency: string
  min: number
  max: number | null
}

const formats = new Map<string, Intl.NumberFormat>()

/** Whole units with the currency's short sign: "₹1,00,000", "$20", "AED 50". */
function money(amount: number, currency: string): string {
  let format = formats.get(currency)
  if (!format) {
    format = new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', {
      style: 'currency',
      currency,
      currencyDisplay: 'narrowSymbol',
      maximumFractionDigits: 0,
    })
    formats.set(currency, format)
  }
  // A no-break space after a code ("AED 50") pastes badly from a shared text.
  return format.format(amount).replace(/\u00a0/g, ' ')
}

/** The number alone, to follow one that has the sign: "$20–30". */
const plain = (amount: number, currency: string) =>
  amount.toLocaleString(currency === 'INR' ? 'en-IN' : 'en-US')

// Google sometimes reports a range from 1: "≈₹1–200" reads like a bug, so a low
// end that is next to nothing is left out, as "under ₹200".
const isNegligible = (price: Price) =>
  price.currency === 'INR'
    ? price.min < 50 && (price.max ?? 0) >= 50
    : price.max != null && price.min <= price.max / 10

/** "≈₹400–800", "≈$20–30", "under $10", "$100+", "Free". */
function priceText(price: Price): string {
  const { currency, min, max } = price
  if (max === 0) return 'Free'
  if (max == null) return `${money(min, currency)}+`
  if (isNegligible(price)) return `under ${money(max, currency)}`
  return min === max
    ? `≈${money(min, currency)}`
    : `≈${money(min, currency)}–${plain(max, currency)}`
}

function rupees(min?: number | null, max?: number | null): Price | null {
  if (min == null && max == null) return null
  return { currency: 'INR', min: min ?? max!, max: max ?? min! }
}

/** Google's own price for a place that does not charge in rupees, or null when
 * it gives none. A free place is free in any currency. */
function localPrice(place: PlaceItem): Price | null {
  const range = place.price_range_local
  if (range && /^[A-Z]{3}$/.test(range.currency)) {
    return { currency: range.currency, min: range.start, max: range.end ?? null }
  }
  return place.price_level === 0 ? { currency: '', min: 0, max: 0 } : null
}

/** For a place abroad with a price level and no amount: "$$". */
function levelMarks(place: PlaceItem): string | null {
  const level = place.price_level
  return level ? currencySign(place).repeat(Math.min(4, level)) : null
}

/** A place's price as Google gives it, before it is a stop in a quest. */
export function placePriceLabel(place: PlaceItem): string | null {
  const price = chargesInRupees(place)
    ? rupees(place.price_range_start_inr, place.price_range_end_inr)
    : localPrice(place)
  if (price) return priceText(price)
  return chargesInRupees(place) ? null : levelMarks(place)
}

type PricedStop = Pick<
  Stop,
  'place' | 'est_cost_per_person_min_inr' | 'est_cost_per_person_max_inr'
>

/** A stop abroad never shows its rupee estimate, though quests made before
 * local prices were kept carry one: it was worked out from what things cost in
 * Indian cities. */
function stopPrice(stop: PricedStop): Price | null {
  return chargesInRupees(stop.place)
    ? rupees(stop.est_cost_per_person_min_inr, stop.est_cost_per_person_max_inr)
    : localPrice(stop.place)
}

/** What a stop costs per person, or null when nothing is known: callers skip
 * it rather than show a made-up number. */
export function stopPriceLabel(stop: PricedStop): string | null {
  const price = stopPrice(stop)
  if (price) return priceText(price)
  return chargesInRupees(stop.place) ? null : levelMarks(stop.place)
}

/** The whole outing per person, or null when it cannot be added up honestly:
 * nothing is priced, or, abroad, a stop costs money and does not say how much,
 * or the stops are in different currencies. */
function questPrice(quest: Quest): Price | null {
  if (quest.stops.every((stop) => chargesInRupees(stop.place))) {
    return rupees(
      quest.est_total_per_person_min_inr,
      quest.est_total_per_person_max_inr,
    )
  }
  let total: Price | null = null
  for (const stop of quest.stops) {
    const price = stopPrice(stop)
    if (!price) {
      if (stop.place.price_level) return null
      continue
    }
    if (price.max === 0) {
      total ??= price
      continue
    }
    if (!total || total.max === 0) {
      total = price
      continue
    }
    if (total.currency !== price.currency) return null
    total = {
      currency: total.currency,
      min: total.min + price.min,
      max: total.max == null || price.max == null ? null : total.max + price.max,
    }
  }
  return total
}

/** The same, as the page shows it: "≈₹800–1,600". */
export function questPriceLabel(quest: Quest): string | null {
  const total = questPrice(quest)
  return total && priceText(total)
}

const middle = (price: Price) => (price.min + (price.max ?? price.min)) / 2

/** Whether `next` costs less than `quest`, or null when there are no prices to
 * tell by. */
export function costsLess(next: Quest, quest: Quest): boolean | null {
  const [after, before] = [questPrice(next), questPrice(quest)]
  if (!after || !before) return null
  if (after.currency !== before.currency && after.max !== 0 && before.max !== 0) return null
  return middle(after) < middle(before)
}

/** How much more or less a swap costs: "+$15". Null for no difference, or when
 * it is not known. `rupeeChange` is the server's figure, which only stands for
 * two places in India. */
export function costChange(
  from: PricedStop,
  to: PricedStop,
  rupeeChange: number,
): { amount: number; label: string } | null {
  let amount = rupeeChange
  let currency = 'INR'
  if (!chargesInRupees(from.place) || !chargesInRupees(to.place)) {
    const before = stopPrice(from)
    const after = stopPrice(to)
    if (!before?.currency || before.currency !== after?.currency) return null
    amount = Math.round(middle(after) - middle(before))
    currency = after.currency
  }
  if (amount === 0) return null
  return {
    amount,
    label: `${amount > 0 ? '+' : '-'}${money(Math.abs(amount), currency)}`,
  }
}
