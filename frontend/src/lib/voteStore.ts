// What this browser remembers about votes: one secret for each, which is how
// the server knows a second tap from a second person. It is made here, sent
// along with a vote and never put in an address.

import type { Quest } from '../types/quest'
import { bytesToBase64Url } from './base64url'

const SECRET_PREFIX = 'moodyeat:vote_'
const NAME_KEY = 'moodyeat:voter_name'
const PLAN_PREFIX = 'quest_'

// For a browser that keeps nothing: good until the page is closed.
const held = new Map<string, string>()

export function newSecret(): string {
  return bytesToBase64Url(window.crypto.getRandomValues(new Uint8Array(18)))
}

export function secretFor(code: string): string | null {
  try {
    return window.localStorage.getItem(SECRET_PREFIX + code) ?? held.get(code) ?? null
  } catch {
    return held.get(code) ?? null
  }
}

export function keepSecret(code: string, secret: string): void {
  held.set(code, secret)
  try {
    window.localStorage.setItem(SECRET_PREFIX + code, secret)
  } catch {
    // Known until the page is closed, that's all.
  }
}

/** The name given in the last vote, to start the box with. It goes nowhere
 * until it is saved in this one. */
export function lastName(): string {
  try {
    return window.localStorage.getItem(NAME_KEY) ?? ''
  } catch {
    return ''
  }
}

export function keepName(name: string): void {
  try {
    if (name) window.localStorage.setItem(NAME_KEY, name)
    else window.localStorage.removeItem(NAME_KEY)
  } catch {
    // Typed again next time, that's all.
  }
}

/** Every plan built or opened in this browser. */
export function keptPlans(): Quest[] {
  const plans: Quest[] = []
  try {
    for (let i = 0; i < window.localStorage.length; i += 1) {
      const key = window.localStorage.key(i)
      if (!key?.startsWith(PLAN_PREFIX)) continue
      try {
        plans.push(JSON.parse(window.localStorage.getItem(key) ?? '') as Quest)
      } catch {
        // Not a plan.
      }
    }
  } catch {
    // Nothing kept.
  }
  return plans
}
