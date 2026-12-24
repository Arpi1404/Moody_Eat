import { type ReactNode, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { useBackCloses } from '../../hooks/useBackCloses'
import { SheetClose, SheetHandle } from '../SheetControls'

/** The panel both sides of a vote use. It lies over the plan page's own bar,
 * and the page behind stands still and out of reach. */
export function VotePanel({
  title,
  text,
  foot,
  children,
  onClose,
}: {
  title: string
  text: ReactNode
  /** Stays in view at the bottom. */
  foot: ReactNode
  children: ReactNode
  onClose: () => void
}) {
  const panel = useRef<HTMLDivElement>(null)

  useBackCloses(true, onClose)

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    const root = document.getElementById('root')
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    if (root) root.inert = true
    panel.current?.focus({ preventScroll: true })
    return () => {
      document.body.style.overflow = previous
      if (root) root.inert = false
      opener?.focus({ preventScroll: true })
    }
  }, [])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  return createPortal(
    <>
      <div className="sheet-overlay vote-overlay" aria-hidden onClick={onClose} />
      <div
        ref={panel}
        className="sheet sheet--foot vote-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="vote-panel-title"
        tabIndex={-1}
      >
        <SheetHandle className="sheet-handle" onClose={onClose} />
        <SheetClose onClose={onClose} />
        <h2 id="vote-panel-title" className="vote-panel-title">
          {title}
        </h2>
        <p className="vote-panel-text">{text}</p>
        {children}
        <div className="sheet-foot">{foot}</div>
      </div>
    </>,
    document.body,
  )
}
