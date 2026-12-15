// A rating of a quest, and the few words someone may add, sent to our server.
//
// Why: the old thumbs vote only went to the analytics tool, so an ad blocker
// or Do Not Track lost it while the visitor was still told thanks. This is our
// own copy, and it never says thanks before the server has said it has it.
//
// What is sent: the rating, the message, the quest's id, the occasion, the
// budget, how the quest was made and its Google place ids in stop order, plus
// a random id for this piece of feedback so a changed rating or an added
// message replaces the earlier post. Nothing else: no title, no place names,
// no notes, no coordinates, no creator name.
//
// A second kind of post comes from the journal: when someone saves a memory
// and ticks "Also send this to MoodyEat", the rating and the one-line note go
// the same way, marked `visited` (see visitFeedbackPayload). It has its own
// feedback id and never touches the card's. Photos and the memory's title are
// never sent.
//
// Unlike swapLog, this IS sent when the browser sends Do Not Track or Global
// Privacy Control. Those signals say "do not track me"; here the person tapped
// a face on purpose to send us something. Analytics events still honour them.
//
// What the browser remembers is what the server last confirmed, under
// `moodyeat:quest_feedback_<quest id>`. The old thumbs votes
// (`moodyeat:feedback_<id>`) never reached our server and are ignored, so
// those visitors see a fresh card.

import { getApiBase } from '../api'
import type { Quest } from '../types/quest'

/** The longest message the server keeps. Mirrored in backend/models.py
 * (QUEST_FEEDBACK_MESSAGE_MAX): change one, change both. */
export const FEEDBACK_MESSAGE_MAX = 500

/** The server keeps at most this many place ids, in stop order. */
const MAX_PLACE_IDS = 10
// Mirrors PLACE_ID_PATTERN in backend/models.py.
const PLACE_ID = /^[A-Za-z0-9_-]{10,400}$/
const FEEDBACK_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const REQUEST_TIMEOUT_MS = 10_000

/** Labels for the faces, worst to best (see ratingFaces.ts). */
export const RATING_LABELS = ['Bad', 'Not great', 'Okay', 'Good', 'Great'] as const

/** The question above the message box: what went wrong for a low rating, what
 * went right for a high one. */
export function messageLabel(rating: number): string {
  return rating <= 3 ? 'What was off?' : 'What did you like?'
}

export interface FeedbackState {
  rating: number
  message: string
}

export interface StoredFeedback extends FeedbackState {
  feedbackId: string
}

const storageKey = (questId: string): string =>
  `moodyeat:quest_feedback_${questId}`

/** What the server last confirmed for this quest, or null if nothing, or if
 * what is stored is not something this code wrote. */
export function readStoredFeedback(questId: string): StoredFeedback | null {
  try {
    const raw = localStorage.getItem(storageKey(questId))
    if (!raw) return null
    const data: unknown = JSON.parse(raw)
    if (typeof data !== 'object' || data === null) return null
    const { feedbackId, rating, message } = data as Record<string, unknown>
    if (typeof feedbackId !== 'string' || !FEEDBACK_ID.test(feedbackId)) {
      return null
    }
    if (!Number.isInteger(rating) || (rating as number) < 1 || (rating as number) > 5) {
      return null
    }
    if (typeof message !== 'string' || message.length > FEEDBACK_MESSAGE_MAX) {
      return null
    }
    return { feedbackId, rating: rating as number, message }
  } catch {
    return null
  }
}

/** Remember what the server confirmed. Never throws: a full or blocked
 * localStorage only means the card starts fresh next visit. */
export function writeStoredFeedback(
  questId: string,
  stored: StoredFeedback,
): void {
  try {
    localStorage.setItem(storageKey(questId), JSON.stringify(stored))
  } catch {
    // Private mode or a full disk.
  }
}

export function newFeedbackId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID()
  }
  const hex = (n: number): string =>
    Array.from({ length: n }, () => Math.floor(Math.random() * 16).toString(16)).join('')
  return `${hex(8)}-${hex(4)}-4${hex(3)}-${(8 + Math.floor(Math.random() * 4)).toString(16)}${hex(3)}-${hex(12)}`
}

/** The request body. Place ids the server would refuse (missing on an old
 * quest, or odd) are left out, so a rating is never turned away over them. */
export function feedbackPayload(
  quest: Quest,
  state: StoredFeedback,
): Record<string, unknown> {
  const placeIds = quest.stops
    .map((stop) => stop.place?.provider_id)
    .filter((id): id is string => typeof id === 'string' && PLACE_ID.test(id))
    .slice(0, MAX_PLACE_IDS)
  return {
    feedback_id: state.feedbackId,
    rating: state.rating,
    message: state.message,
    quest_id: quest.id,
    occasion: quest.occasion,
    budget: quest.total_cost_estimate,
    quest_origin: quest.origin ?? null,
    place_ids: placeIds,
  }
}

/** The request body for a rating sent from the journal after an outing: the
 * same fields as the quest page's card, marked `visited`, with the one-line
 * note as the message. It has its own feedback id, never the card's. Nothing
 * from the journal entry but the rating and the note is passed in, so photos
 * and the title cannot get into it. */
export function visitFeedbackPayload(
  quest: Quest,
  visit: { feedbackId: string; rating: number; note: string },
): Record<string, unknown> {
  return {
    ...feedbackPayload(quest, {
      feedbackId: visit.feedbackId,
      rating: visit.rating,
      message: visit.note.trim().slice(0, FEEDBACK_MESSAGE_MAX),
    }),
    visited: true,
  }
}

export type VisitSendStatus =
  | { kind: 'sending' }
  | { kind: 'confirmed' }
  /** `retry` posts the same payload again, with the same feedback id, so it
   * can never make a second entry. */
  | { kind: 'failed'; retry: () => void }

/** Send one visit rating and say how it went, in order: 'sending' first, then
 * 'confirmed' only once `send` has resolved, or 'failed' if it rejected. It
 * never throws, and a `report` that throws (the page has gone) changes
 * nothing. Resolves when the final status has been reported. */
export async function sendVisitFeedback(options: {
  payload: Record<string, unknown>
  send: (payload: Record<string, unknown>) => Promise<void>
  report: (status: VisitSendStatus) => void
}): Promise<void> {
  const { payload, send, report } = options
  const say = (status: VisitSendStatus): void => {
    try {
      report(status)
    } catch {
      // Nobody is listening any more.
    }
  }
  say({ kind: 'sending' })
  try {
    await send(payload)
  } catch {
    say({
      kind: 'failed',
      retry: () => {
        void sendVisitFeedback(options)
      },
    })
    return
  }
  say({ kind: 'confirmed' })
}

/** POST the payload. Resolves when the server has kept it; rejects on a
 * network error, a refusal or no answer within about ten seconds, so the card
 * can say so instead of waiting for ever. */
export async function sendFeedback(
  payload: Record<string, unknown>,
): Promise<void> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS)
  try {
    const res = await fetch(`${getApiBase()}/api/quest/feedback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      // Lets the request finish if the page is closed right after a tap.
      keepalive: true,
      signal: controller.signal,
    })
    if (!res.ok) throw new Error(`feedback_${res.status}`)
  } finally {
    clearTimeout(timer)
  }
}

export type SenderPhase = 'idle' | 'saving' | 'failed'

export interface SenderSnapshot {
  phase: SenderPhase
  /** The rating the person last tapped, confirmed or not. */
  rating: number | null
  /** What the server last confirmed; null until it has confirmed something. */
  confirmed: FeedbackState | null
  /** Which of the two the last confirmation was about. */
  confirmedKind: 'rating' | 'message' | null
}

export interface FeedbackSender {
  /** The person tapped a face. */
  setRating(rating: number): void
  /** The person pressed Send. Only text passed here ever leaves the browser;
   * a draft in the box is not known to the sender. */
  sendMessage(message: string): void
  /** Send the current state again after a failure. */
  retry(): void
  subscribe(listener: () => void): () => void
  getSnapshot(): SenderSnapshot
}

const sameState = (a: FeedbackState | null, b: FeedbackState | null): boolean =>
  a !== null && b !== null && a.rating === b.rating && a.message === b.message

/** Keeps the server in step with what the person has chosen, one request at a
 * time. If they change their mind while a request is out, only the latest
 * state is sent once it comes back, so an older answer can never overwrite a
 * newer one and a run of quick taps is two requests, not five.
 *
 * `send` gets the whole state and resolves once the server has kept it.
 * `onConfirmed` runs after each confirmed request, whether or not anything is
 * still listening: a card closed mid-request still records the write. */
export function createFeedbackSender(options: {
  initial: FeedbackState | null
  send: (state: FeedbackState) => Promise<void>
  onConfirmed: (state: FeedbackState, previous: FeedbackState | null) => void
}): FeedbackSender {
  const { initial, send, onConfirmed } = options
  const listeners = new Set<() => void>()
  let confirmed = initial
  let wantedRating = initial ? initial.rating : null
  // The message to send along with a rating: the last one confirmed, or the
  // last one Send was pressed for. Never a draft.
  let wantedMessage = initial ? initial.message : ''
  let confirmedKind: SenderSnapshot['confirmedKind'] = initial
    ? initial.message
      ? 'message'
      : 'rating'
    : null
  let phase: SenderPhase = 'idle'
  let running = false
  // After a failure the server may still have kept what was sent (the answer
  // was lost, not the request), so `confirmed` is no longer proof of what it
  // holds: the next choice is sent even if it matches.
  let unsure = false
  let snapshot: SenderSnapshot = { phase, rating: wantedRating, confirmed, confirmedKind }

  const publish = (): void => {
    snapshot = { phase, rating: wantedRating, confirmed, confirmedKind }
    listeners.forEach((listener) => listener())
  }

  const wanted = (): FeedbackState | null =>
    wantedRating === null ? null : { rating: wantedRating, message: wantedMessage }

  async function run(): Promise<void> {
    if (running) return
    running = true
    try {
      for (;;) {
        const state = wanted()
        if (!state || (!unsure && sameState(state, confirmed))) {
          phase = 'idle'
          publish()
          return
        }
        phase = 'saving'
        publish()
        try {
          await send(state)
        } catch {
          unsure = true
          // A newer choice made while this was out replaces the one that
          // failed; otherwise the person is told, and can try again.
          if (sameState(wanted(), state)) {
            phase = 'failed'
            publish()
            return
          }
          continue
        }
        unsure = false
        const previous = confirmed
        confirmed = state
        // Taking a message back leaves the rating: that is what we then hold.
        confirmedKind =
          state.message && state.message !== previous?.message ? 'message' : 'rating'
        try {
          onConfirmed(state, previous)
        } catch {
          // A bookkeeping error must not stop the next request.
        }
        publish()
      }
    } finally {
      running = false
    }
  }

  return {
    setRating(rating) {
      wantedRating = rating
      if (running) {
        publish()
        return
      }
      void run()
    },
    sendMessage(message) {
      // The rating is tapped first: there is nothing to attach a message to.
      if (wantedRating === null) return
      wantedMessage = message
      if (running) return
      void run()
    },
    retry() {
      if (running || phase !== 'failed') return
      void run()
    },
    subscribe(listener) {
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
    getSnapshot: () => snapshot,
  }
}

export interface QuestFeedbackSender extends FeedbackSender {
  /** Tell the sender what the quest looks like now, for the next request: a
   * swap changes the places while the card stays. */
  setQuest(quest: Quest): void
}

/** The sender for one quest's card: reads and writes what the browser
 * remembers, posts to our server, and reports the first rating and each new
 * message to `onEvent` (counts only, never the words). Requests that are
 * still out when the card goes away finish and are remembered. */
export function createQuestFeedbackSender(
  firstQuest: Quest,
  onEvent: (event: 'rating' | 'message', quest: Quest, state: FeedbackState) => void,
): QuestFeedbackSender {
  let quest = firstQuest
  const stored = readStoredFeedback(quest.id)
  const feedbackId = stored?.feedbackId ?? newFeedbackId()
  const sender = createFeedbackSender({
    initial: stored ? { rating: stored.rating, message: stored.message } : null,
    send: (state) => sendFeedback(feedbackPayload(quest, { feedbackId, ...state })),
    onConfirmed: (state, previous) => {
      writeStoredFeedback(quest.id, { feedbackId, ...state })
      if (!previous) onEvent('rating', quest, state)
      if (state.message && state.message !== previous?.message) {
        onEvent('message', quest, state)
      }
    },
  })
  return {
    ...sender,
    setQuest(next) {
      quest = next
    },
  }
}
