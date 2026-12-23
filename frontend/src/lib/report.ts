// A report of a shared quest or a creator page, sent to our server.
//
// What is sent: which kind of thing, its short code or handle, the reason the
// visitor picked, the words they added, and a random id for this report so a
// retry never makes a second one. Nothing else about the sender.
//
// Unlike analytics this ignores Do Not Track: the person tapped Send on
// purpose. The words never go to analytics.

import { getApiBase } from '../api'

/** The longest message the server keeps. Mirrored in the backend: change one,
 * change both. */
export const REPORT_MESSAGE_MAX = 500

export type ReportKind = 'quest' | 'page'

export type ReportReason =
  | 'hateful'
  | 'sexual_or_violent'
  | 'private_details'
  | 'spam'
  | 'impersonation'
  | 'other'

/** The choices, in the order they are shown. */
export const REPORT_REASONS: readonly { id: ReportReason; label: string }[] = [
  { id: 'hateful', label: 'Hateful, rude or threatening' },
  { id: 'sexual_or_violent', label: 'Sexual or violent' },
  { id: 'private_details', label: "Someone's private details" },
  { id: 'spam', label: 'Spam or an advert' },
  { id: 'impersonation', label: 'Pretends to be someone else' },
  { id: 'other', label: 'Something else' },
]

/** The visitor's words for a reason, or the stored id if it is not known. */
export function reasonLabel(reason: string): string {
  return REPORT_REASONS.find((r) => r.id === reason)?.label ?? reason
}

const REQUEST_TIMEOUT_MS = 10_000

export function newReportId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID()
  }
  const hex = (n: number): string =>
    Array.from({ length: n }, () => Math.floor(Math.random() * 16).toString(16)).join('')
  return `${hex(8)}-${hex(4)}-4${hex(3)}-${(8 + Math.floor(Math.random() * 4)).toString(16)}${hex(3)}-${hex(12)}`
}

/** The words as they are sent: trimmed, then cut to the limit. */
export function cleanMessage(message: string): string {
  return message.trim().slice(0, REPORT_MESSAGE_MAX)
}

export interface ReportInput {
  /** Reuse the same one when the visitor retries. */
  reportId: string
  kind: ReportKind
  target: string
  reason: ReportReason
  message: string
}

export function reportPayload(input: ReportInput): Record<string, unknown> {
  return {
    report_id: input.reportId,
    kind: input.kind,
    target: input.target,
    reason: input.reason,
    message: cleanMessage(input.message),
  }
}

/** POST the report. 'sent' only when the server answered 204 (or any success);
 * anything else, including no answer in about ten seconds, is 'failed'. Never
 * throws. */
export async function sendReport(
  input: ReportInput,
  /** The API's address; a test passes its own. */
  base: string = getApiBase(),
): Promise<'sent' | 'failed'> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS)
  try {
    const res = await fetch(`${base}/api/report`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(reportPayload(input)),
      signal: controller.signal,
    })
    return res.ok ? 'sent' : 'failed'
  } catch {
    return 'failed'
  } finally {
    clearTimeout(timer)
  }
}
