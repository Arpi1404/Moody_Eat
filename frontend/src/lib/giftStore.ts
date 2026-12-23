// What a tab remembers about presents. All of it is a convenience: with no
// storage (some private modes) everything still works.

const INTENT_KEY = 'moodyeat:gift_intent'
const OPENED_PREFIX = 'moodyeat:gift_opened:'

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
