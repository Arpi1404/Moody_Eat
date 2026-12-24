import { useLayoutEffect, useRef, type ReactNode } from 'react'

/** Where the bubble sits relative to the control it points at. */
export type CoachPlacement = 'below-start' | 'above'

/** Space kept between the bubble and the edge of the screen. */
const GUTTER = 12

/** A one-time pointer attached to the control it explains.
 *
 * Render it inside a positioned wrapper around that control. It never takes
 * focus, never blocks the page and never scrolls it: "Got it", or simply using
 * the control, sends it away. */
export function CoachMark({
  placement,
  title,
  children,
  onDismiss,
}: {
  placement: CoachPlacement
  title: string
  children: ReactNode
  onDismiss: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)

  // A centred bubble next to a control near the side of the screen would hang
  // off the edge. Slide it back in; the arrow stays on the control.
  useLayoutEffect(() => {
    if (placement !== 'above') return
    const node = ref.current
    if (!node) return
    const fit = () => {
      node.style.setProperty('--coach-shift', '0px')
      const rect = node.getBoundingClientRect()
      const width = document.documentElement.clientWidth
      let shift = 0
      if (rect.left < GUTTER) shift = GUTTER - rect.left
      else if (rect.right > width - GUTTER) shift = width - GUTTER - rect.right
      node.style.setProperty('--coach-shift', `${Math.round(shift)}px`)
    }
    fit()
    window.addEventListener('resize', fit)
    return () => window.removeEventListener('resize', fit)
  }, [placement])

  return (
    <div ref={ref} className={`coach coach--${placement}`} role="note">
      <div className="coach-bubble">
        <p className="coach-text">
          <strong>{title}</strong> {children}
        </p>
        <button type="button" className="coach-dismiss" onClick={onDismiss}>
          Got it
        </button>
      </div>
      <span className="coach-arrow" aria-hidden />
    </div>
  )
}
