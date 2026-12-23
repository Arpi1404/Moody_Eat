import { useState } from 'react'
import { track } from '../lib/analytics'
import { readGiftIntent, setGiftIntent } from '../lib/giftStore'

export type WrapSource = 'plan' | 'share' | 'bar'

/** A quest page's side of wrapping: whether the sheet is open, which button
 * gets the keyboard back, and whether they came here to wrap something. */
export function useGiftWrap() {
  const [opened, setOpened] = useState<{ opener: HTMLElement | null } | null>(null)
  const [intent, setIntent] = useState(readGiftIntent)

  const open = (source: WrapSource, opener: HTMLElement | null) => {
    // Said once, on /gift: after the first wrapping the bar says Share again.
    setGiftIntent(false)
    setIntent(false)
    track('gift_wrap_opened', { source })
    setOpened({ opener })
  }

  return { opened, intent, open, close: () => setOpened(null) }
}
