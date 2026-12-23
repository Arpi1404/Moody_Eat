import { useRef, type PointerEvent } from 'react'
import { pulledShut } from '../lib/pullToClose'

/** The ✕ in the corner of a panel. */
export function SheetClose({
  onClose,
  disabled,
}: {
  onClose: () => void
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      className="sheet-close"
      aria-label="Close"
      onClick={onClose}
      disabled={disabled}
    >
      <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden>
        <path
          d="M3 3l8 8M11 3l-8 8"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
        />
      </svg>
    </button>
  )
}

/** The bar at the top of a panel. Pulled down, the panel follows the finger
 * and closes. Hidden from screen readers: the ✕ does the same for them.
 *
 * The panel is moved with `translate`, which adds to the `transform` its own
 * opening animation holds. */
export function SheetHandle({
  className,
  onClose,
}: {
  /** The panel's own class for the bar itself. */
  className: string
  onClose: () => void
}) {
  const pull = useRef<{ panel: HTMLElement; y: number; at: number } | null>(null)

  const start = (event: PointerEvent<HTMLDivElement>) => {
    const panel = event.currentTarget.closest<HTMLElement>('[role="dialog"]')
    if (!panel || event.button !== 0) return
    event.currentTarget.setPointerCapture(event.pointerId)
    pull.current = { panel, y: event.clientY, at: event.timeStamp }
    panel.style.transition = 'none'
  }

  const move = (event: PointerEvent<HTMLDivElement>) => {
    if (!pull.current) return
    const down = Math.max(0, event.clientY - pull.current.y)
    pull.current.panel.style.translate = `0 ${down}px`
  }

  const end = (event: PointerEvent<HTMLDivElement>) => {
    if (!pull.current) return
    const { panel, y, at } = pull.current
    pull.current = null
    const shut =
      event.type === 'pointerup' &&
      pulledShut(event.clientY - y, event.timeStamp - at)
    // Back in place either way: a panel that is busy does not close.
    panel.style.transition = 'translate 0.2s ease'
    panel.style.translate = ''
    if (shut) onClose()
  }

  return (
    <div
      className="sheet-grab"
      aria-hidden
      onPointerDown={start}
      onPointerMove={move}
      onPointerUp={end}
      onPointerCancel={end}
    >
      <div className={className} />
    </div>
  )
}
