// What a tab remembers about presents. All of it is a convenience: with no
// storage (some private modes) everything still works.

import { type GiftWrap, cleanWrap } from './gift'

const INTENT_KEY = 'moodyeat:gift_intent'
const OPENED_PREFIX = 'moodyeat:gift_opened:'
const DRAFT_PREFIX = 'moodyeat:gift_draft:'

function read(key: string): boolean {
  try {
    return window.sessionStorage.getItem(key) === '1'
  } catch {
    return false
  }
}

function write(key: string, on: boolean): void {
  try {
    if (on) window.sessionStorage.setItem(key, '1')
    else window.sessionStorage.removeItem(key)
  } catch {
    // Not remembered, that's all.
  }
}

/** They said on /gift that they are planning this to give away. */
export const readGiftIntent = (): boolean => read(INTENT_KEY)
export const setGiftIntent = (on: boolean): void => write(INTENT_KEY, on)

/** This present has been unwrapped, so Back does not wrap it up again. */
export const wasUnwrapped = (gift: string): boolean => read(OPENED_PREFIX + gift)
export const rememberUnwrapped = (gift: string): void => write(OPENED_PREFIX + gift, true)

/** The names and the note typed for a plan, for as long as the tab is open.
 * WhatsApp can take the page's place while it is sent, and Back closes the
 * sheet: neither should lose what was written. */
export function readDraft(questId: string): GiftWrap | null {
  try {
    const kept = window.sessionStorage.getItem(DRAFT_PREFIX + questId)
    return kept ? cleanWrap(JSON.parse(kept)) : null
  } catch {
    return null
  }
}

export function saveDraft(questId: string, draft: GiftWrap): void {
  try {
    window.sessionStorage.setItem(DRAFT_PREFIX + questId, JSON.stringify(draft))
  } catch {
    // Not remembered, that's all.
  }
}
