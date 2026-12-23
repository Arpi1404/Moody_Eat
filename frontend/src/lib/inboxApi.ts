// The team's feedback inbox: reading what visitors rated and wrote, and
// deleting an entry. See backend/feedback_routes.py. Every call carries the
// inbox key, which is never shown or logged.

import { getApiBase } from '../api'

/** Long enough for a slow phone connection, short enough that the page never
 * hangs. */
export const INBOX_TIMEOUT_MS = 15_000

export type InboxFailure =
  /** The server checked the key and turned it down. */
  | 'bad_key'
  /** A key that was checked, found wrong, and one wrong key too many. */
  | 'too_many'
  /** Too many requests in a minute. Says nothing about the key. */
  | 'busy'
  /** Offline, no answer in time, or a server error. */
  | 'unavailable'

const MESSAGES: Record<InboxFailure, string> = {
  bad_key: "This link doesn't work. It may have been replaced with a new one.",
  too_many: "Too many tries with a link that doesn't work. Wait a few minutes.",
  busy: "That's a lot of requests at once. Wait a minute, then try again.",
  unavailable: "Can't reach the feedback right now. Try again in a moment.",
}

export class InboxError extends Error {
  readonly reason: InboxFailure

  constructor(reason: InboxFailure) {
    super(MESSAGES[reason])
    this.reason = reason
  }
}

/** Whether the server checked the key and turned it down. It answers
 * 'too_many' only to a key that is wrong, so that key is as dead as any. Being
 * offline is never this. */
export function isDeadKey(err: unknown): boolean {
  return (
    err instanceof InboxError &&
    (err.reason === 'bad_key' || err.reason === 'too_many')
  )
}

/** What a reply that is not a success means. */
export function failureFrom(status: number, body: unknown): InboxError {
  if (status === 401) return new InboxError('bad_key')
  if (status === 429) {
    const code = (body as { detail?: { code?: unknown } } | null)?.detail?.code
    return new InboxError(code === 'too_many' ? 'too_many' : 'busy')
  }
  return new InboxError('unavailable')
}

export interface InboxPlace {
  placeId: string
  /** From our own catalogue; null for other quests and swapped-in places. */
  name: string | null
}

export interface InboxEntry {
  feedbackId: string
  createdAt: string
  updatedAt: string
  rating: number
  message: string
  questId: string | null
  occasion: string | null
  budget: string | null
  questOrigin: string | null
  /** Set only when the quest is in our catalogue. */
  questTitle: string | null
  /** The rating came after an outing, from the journal. What the person said;
   * not checked. False when the server does not say. */
  visited: boolean
  places: InboxPlace[]
}

/** One report of a shared quest or a creator page. */
export interface InboxReport {
  reportId: string
  kind: 'quest' | 'page'
  /** The quest's short code, or the page's handle. */
  target: string
  reason: string
  message: string
  createdAt: string
  /** Set once the team has taken the quest or page down. */
  takenDownAt: string | null
  /** False when the quest or page is already gone. */
  targetExists: boolean
}

export interface Inbox {
  entries: InboxEntry[]
  /** True when there is more feedback than the newest 500 shown. */
  more: boolean
  /** Newest first. Empty from an older server that has none. */
  reports: InboxReport[]
  /** True when there are more reports than the newest 200 shown. */
  reportsMore: boolean
}

const str = (value: unknown): string | null =>
  typeof value === 'string' && value ? value : null

/** One entry from the server, read defensively. Null when it cannot be shown
 * (no id, or no rating from 1 to 5). */
export function parseEntry(raw: unknown): InboxEntry | null {
  if (typeof raw !== 'object' || raw === null) return null
  const r = raw as Record<string, unknown>
  const feedbackId = str(r.feedback_id)
  const rating = r.rating
  if (
    !feedbackId ||
    typeof rating !== 'number' ||
    !Number.isInteger(rating) ||
    rating < 1 ||
    rating > 5
  ) {
    return null
  }
  const places: InboxPlace[] = []
  if (Array.isArray(r.places)) {
    for (const item of r.places) {
      const place = (item ?? {}) as Record<string, unknown>
      const placeId = str(place.place_id)
      if (placeId) places.push({ placeId, name: str(place.name) })
    }
  }
  return {
    feedbackId,
    createdAt: str(r.created_at) ?? '',
    updatedAt: str(r.updated_at) ?? str(r.created_at) ?? '',
    rating,
    message: typeof r.message === 'string' ? r.message : '',
    questId: str(r.quest_id),
    occasion: str(r.occasion),
    budget: str(r.budget),
    questOrigin: str(r.quest_origin),
    questTitle: str(r.quest_title),
    visited: r.visited === true,
    places,
  }
}

/** One report from the server, read defensively. Null when it cannot be
 * shown (no id, no target, or a kind that is not a quest or a page). */
export function parseReport(raw: unknown): InboxReport | null {
  if (typeof raw !== 'object' || raw === null) return null
  const r = raw as Record<string, unknown>
  const reportId = str(r.report_id)
  const target = str(r.target)
  if (!reportId || !target || (r.kind !== 'quest' && r.kind !== 'page')) {
    return null
  }
  return {
    reportId,
    kind: r.kind,
    target,
    reason: str(r.reason) ?? 'other',
    message: typeof r.message === 'string' ? r.message : '',
    createdAt: str(r.created_at) ?? '',
    takenDownAt: str(r.taken_down_at),
    targetExists: r.target_exists !== false,
  }
}

export function parseInbox(raw: unknown): Inbox {
  const r = (typeof raw === 'object' && raw !== null ? raw : {}) as Record<
    string,
    unknown
  >
  const entries = (Array.isArray(r.entries) ? r.entries : [])
    .map(parseEntry)
    .filter((entry): entry is InboxEntry => entry !== null)
  const reports = (Array.isArray(r.reports) ? r.reports : [])
    .map(parseReport)
    .filter((report): report is InboxReport => report !== null)
  return {
    entries,
    more: r.more === true,
    reports,
    reportsMore: r.reports_more === true,
  }
}

/** One request to the inbox routes: the reply when it is a success, otherwise
 * an InboxError that says why. `base` is the API's address. */
export async function inboxRequest(
  base: string,
  path: string,
  key: string,
  method: 'GET' | 'DELETE' | 'POST',
): Promise<Response> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), INBOX_TIMEOUT_MS)
  try {
    const res = await fetch(`${base}${path}`, {
      method,
      headers: { Authorization: `Bearer ${key}` },
      cache: 'no-store',
      signal: controller.signal,
    })
    if (res.ok) return res
    throw failureFrom(res.status, await res.json().catch(() => null))
  } catch (err) {
    if (err instanceof InboxError) throw err
    // Offline, no answer in time, or a reply that could not be read.
    throw new InboxError('unavailable')
  } finally {
    clearTimeout(timer)
  }
}

export async function fetchInbox(key: string): Promise<Inbox> {
  const res = await inboxRequest(getApiBase(), '/api/feedback/inbox', key, 'GET')
  return parseInbox(await res.json().catch(() => null))
}

/** Deletes one entry for good. Resolves also when it was already gone. */
export async function deleteEntry(
  key: string,
  feedbackId: string,
): Promise<void> {
  await inboxRequest(
    getApiBase(),
    `/api/feedback/inbox/${encodeURIComponent(feedbackId)}`,
    key,
    'DELETE',
  )
}

/** Deletes one report for good. Resolves also when it was already gone. */
export async function deleteReport(
  key: string,
  reportId: string,
): Promise<void> {
  await inboxRequest(
    getApiBase(),
    `/api/feedback/inbox/reports/${encodeURIComponent(reportId)}`,
    key,
    'DELETE',
  )
}

/** Takes the reported quest or page down for good. Resolves true when it was
 * taken down now, false when it was already gone. */
export async function takeDownReport(
  key: string,
  reportId: string,
): Promise<boolean> {
  const res = await inboxRequest(
    getApiBase(),
    `/api/feedback/inbox/reports/${encodeURIComponent(reportId)}/take-down`,
    key,
    'POST',
  )
  const body: unknown = await res.json().catch(() => null)
  return (body as { taken_down?: unknown } | null)?.taken_down === true
}
