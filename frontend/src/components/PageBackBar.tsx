import { type MouseEvent, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

/** A slim bar pinned to the top of the screen on phones, with a way back and,
 * once the page's own title has scrolled away, that title.
 *
 * The site's top bar is hidden on phones and the page has no bottom nav, so
 * without this a visitor who has scrolled has nothing on screen that leads
 * back. From 768px up it is hidden and the page keeps its usual controls.
 *
 * Render it as the first child of the page's `<main>`. `titleEl` is the page's
 * own title field: the bar shows the title only while that field is out of
 * sight, so the two never read as a repeat. */
export function PageBackBar({
  to,
  linkState,
  label,
  title,
  titleEl,
  onBack,
}: {
  to: string
  /** Router state for the link when it is followed as a plain link. */
  linkState?: unknown
  /** The place the link leads to, as a word: "Home", "Saved". */
  label: string
  title?: string
  titleEl?: HTMLElement | null
  onBack: (event: MouseEvent<HTMLAnchorElement>) => void
}) {
  const barRef = useRef<HTMLDivElement>(null)
  const sentinelRef = useRef<HTMLDivElement>(null)
  const [scrolled, setScrolled] = useState(false)
  const [showTitle, setShowTitle] = useState(false)

  // The hairline appears once the page has moved a few pixels. A thin marker
  // at the very top of the page tells us, without listening to scroll.
  useEffect(() => {
    const marker = sentinelRef.current
    if (!marker || typeof IntersectionObserver === 'undefined') return
    const watcher = new IntersectionObserver(([entry]) =>
      setScrolled(!entry.isIntersecting),
    )
    watcher.observe(marker)
    return () => watcher.disconnect()
  }, [])

  // The title fades in when the page's own title field has gone under the bar.
  useEffect(() => {
    if (!titleEl || typeof IntersectionObserver === 'undefined') return
    const height = barRef.current?.offsetHeight ?? 48
    const watcher = new IntersectionObserver(
      ([entry]) =>
        setShowTitle(!entry.isIntersecting && entry.boundingClientRect.top < height),
      { rootMargin: `-${height}px 0px 0px 0px` },
    )
    watcher.observe(titleEl)
    return () => watcher.disconnect()
  }, [titleEl])

  return (
    <>
      <div ref={sentinelRef} className="page-back-sentinel" aria-hidden />
      <div
        ref={barRef}
        className={`page-back-bar${scrolled ? ' page-back-bar--scrolled' : ''}`}
      >
        <Link
          to={to}
          state={linkState}
          className="page-back-link"
          aria-label={`Back to ${label.toLowerCase()}`}
          onClick={onBack}
        >
          <svg
            className="page-back-icon"
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            aria-hidden
          >
            <path
              d="M15 6l-6 6 6 6"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <span>{label}</span>
        </Link>
        {title ? (
          <span
            className={`page-back-title${showTitle ? ' page-back-title--shown' : ''}`}
            aria-hidden
          >
            {title}
          </span>
        ) : null}
      </div>
    </>
  )
}
