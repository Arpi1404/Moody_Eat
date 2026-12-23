// What the inbox page works out from its entries: the summary, the filter, a
// line of context and the date. Pure, so each is tested without a browser.

import type { InboxEntry, InboxReport } from './inboxApi'
import { occasionLabel } from './occasions'
import { googleMapsPlaceUrl } from './placeLinks'

export type InboxFilter = 'all' | 'low' | 'visited'

/** Ratings that count as low. */
export const LOW_RATING_MAX = 2

export interface InboxSummary {
  total: number
  /** To two decimals; null with no ratings. */
  average: number | null
  /** Count per rating, 1 to 5. */
  byRating: Record<1 | 2 | 3 | 4 | 5, number>
  withMessage: number
  /** Ratings that came after an outing. */
  visited: number
}

export function summarizeEntries(entries: InboxEntry[]): InboxSummary {
  const byRating = { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 }
  let sum = 0
  let withMessage = 0
  let visited = 0
  for (const entry of entries) {
    byRating[entry.rating as 1 | 2 | 3 | 4 | 5] += 1
    sum += entry.rating
    if (entry.message.trim()) withMessage += 1
    if (entry.visited === true) visited += 1
  }
  return {
    total: entries.length,
    average: entries.length ? Math.round((sum / entries.length) * 100) / 100 : null,
    byRating,
    withMessage,
    visited,
  }
}

/** "4.2 out of 5". */
export function averageText(average: number | null): string {
  return average === null ? '' : `${average.toFixed(1)} out of 5`
}

export function isLow(entry: InboxEntry): boolean {
  return entry.rating <= LOW_RATING_MAX
}

/** Came after an outing. A missing field counts as no. */
export function isVisited(entry: InboxEntry): boolean {
  return entry.visited === true
}

export function filterEntries(
  entries: InboxEntry[],
  filter: InboxFilter,
): InboxEntry[] {
  if (filter === 'low') return entries.filter(isLow)
  if (filter === 'visited') return entries.filter(isVisited)
  return entries
}

/** "3 ratings, 2 with a message, 1 after going." The last part only when
 * there is one. */
export function summaryText(summary: InboxSummary): string {
  const ratings = `${summary.total} ${summary.total === 1 ? 'rating' : 'ratings'}`
  const after = summary.visited > 0 ? `, ${summary.visited} after going` : ''
  return `${ratings}, ${summary.withMessage} with a message${after}.`
}

/** The heading over the list, and what it says when nothing is in it. */
export const FILTER_TEXT: Record<InboxFilter, { title: string; none: string }> = {
  all: { title: 'Newest first', none: 'No feedback yet.' },
  low: { title: 'Low ratings', none: 'No low ratings in these entries.' },
  visited: {
    title: 'After going',
    none: 'Nothing after going in these entries.',
  },
}

/** The entries left after one is deleted. */
export function withoutEntry(
  entries: InboxEntry[],
  feedbackId: string,
): InboxEntry[] {
  return entries.filter((entry) => entry.feedbackId !== feedbackId)
}

const BUDGET_NAMES: Record<string, string> = {
  cheap: 'Cheap',
  mid: 'Mid',
  splurge: 'Splurge',
}

const ORIGIN_NAMES: Record<string, string> = {
  generated: 'Built for them',
  curated: 'Ready-made quest',
  custom: 'Made by a visitor',
}

/** "Date · Splurge · Ready-made quest": what the quest was, from stored words
 * that may be anything. Parts that are missing or unknown are left out. */
export function contextLine(entry: InboxEntry): string {
  return [
    occasionLabel(entry.occasion),
    entry.budget ? BUDGET_NAMES[entry.budget] : null,
    entry.questOrigin ? ORIGIN_NAMES[entry.questOrigin] : null,
  ]
    .filter(Boolean)
    .join(' · ')
}

/** The date and time in the reader's own timezone, or '' if the stored time
 * cannot be read. A time with no zone was written in UTC. */
export function whenText(iso: string, locale?: string): string {
  if (!iso) return ''
  const zoned = /(?:Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`
  const date = new Date(zoned)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' })
}

/** What a place link says: its name, or "Stop 2" when we have none. */
export function placeLabel(name: string | null, index: number): string {
  return name ?? `Stop ${index + 1}`
}

/** The place's Google Maps page, by place id. */
export function placeUrl(placeId: string, name: string | null): string {
  return googleMapsPlaceUrl({
    name: name ?? 'Place',
    address: '',
    lat: 0,
    lng: 0,
    provider_id: placeId,
  })
}

/** The quest's preview page, for a catalogue quest. A quest id is a UUID; one
 * that is not is never turned into a link. */
export function questPreviewPath(questId: string | null): string | null {
  return questId && /^[0-9a-f-]{36}$/i.test(questId)
    ? `/quest/preview/${questId}`
    : null
}

/** The reports left after one is deleted. */
export function withoutReport(
  reports: InboxReport[],
  reportId: string,
): InboxReport[] {
  return reports.filter((report) => report.reportId !== reportId)
}

/** The reports after one is taken down. The server marks it taken down
 * whether or not the thing was still there, so this does too. Every other
 * report of the same quest or page is now about something that is gone. */
export function reportsAfterTakeDown(
  reports: InboxReport[],
  reportId: string,
  now: string,
): InboxReport[] {
  const done = reports.find((report) => report.reportId === reportId)
  if (!done) return reports
  return reports.map((report) => {
    if (report.reportId === reportId) {
      return { ...report, takenDownAt: report.takenDownAt ?? now, targetExists: false }
    }
    return report.kind === done.kind && report.target === done.target
      ? { ...report, targetExists: false }
      : report
  })
}
