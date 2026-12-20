import { useEffect, useRef } from 'react'
import { useLocation } from 'react-router-dom'
import { panelOpened } from '../lib/panelHistory'

/** Back closes this panel while it is open, instead of leaving the page.
 * `close` is what its ✕ or Cancel does. */
export function useBackCloses(open: boolean, close: () => void): void {
  // Changes when another page takes this one's place under the panel, as a
  // shuffled plan does. The panel then needs a step on that page.
  const { key } = useLocation()
  const latest = useRef(close)
  useEffect(() => {
    latest.current = close
  })
  useEffect(
    () => (open ? panelOpened(() => latest.current()) : undefined),
    [open, key],
  )
}
