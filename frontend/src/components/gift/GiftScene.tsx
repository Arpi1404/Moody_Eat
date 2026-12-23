import { type ReactNode, useEffect, useRef, useState } from 'react'
import type { GiftPaper } from '../../lib/gift'
import { rememberUnwrapped, wasUnwrapped } from '../../lib/giftStore'
import { Parcel, Scraps } from './Parcel'

type State = 'wrapped' | 'opening' | 'open'

/** How long the untying and tearing take (see gift.css). */
const UNWRAP_MS = 2300

/** A present on a whole screen: the parcel over what is inside it. */
export function GiftScene({
  paper,
  to,
  from,
  label,
  remember,
  focusKey,
  onUnwrap,
  children,
}: {
  paper: GiftPaper
  to: string
  from: string
  label: string
  /** Names this present, so that coming back finds it open. */
  remember?: string
  /** Changes when the card inside is redrawn, so its new headline is focused. */
  focusKey?: string
  onUnwrap?: () => void
  children: ReactNode
}) {
  const [state, setState] = useState<State>(() =>
    remember && wasUnwrapped(remember) ? 'open' : 'wrapped',
  )
  // Unwrapped just now, not found already open.
  const [tapped, setTapped] = useState(false)
  const inside = useRef<HTMLElement>(null)
  const timer = useRef<number | null>(null)

  useEffect(
    () => () => {
      if (timer.current) window.clearTimeout(timer.current)
    },
    [],
  )

  useEffect(() => {
    if (state !== 'open' || !tapped) return
    inside.current
      ?.querySelector<HTMLElement>('[data-gift-focus]')
      ?.focus({ preventScroll: true })
  }, [state, tapped, focusKey])

  const unwrap = () => {
    if (state !== 'wrapped') return
    navigator.vibrate?.([12, 60, 18, 40, 26])
    setState('opening')
    setTapped(true)
    if (remember) rememberUnwrapped(remember)
    onUnwrap?.()
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    timer.current = window.setTimeout(() => setState('open'), still ? 150 : UNWRAP_MS)
  }

  return (
    <div className="gift" data-paper={paper} data-state={state}>
      {/* Out of reach until it is open, or a Tab would scroll to it. */}
      <section ref={inside} className="gift-inside" inert={state !== 'open'}>
        {children}
      </section>
      <Parcel to={to} from={from} hint="Tap to unwrap" label={label} onUnwrap={unwrap} />
      <Scraps />
    </div>
  )
}
