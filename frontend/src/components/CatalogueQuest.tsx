// The two ways the home page shows a catalogue quest: the plan at the top of
// the page, and the cards in the row further down.
//
// Everything inside a button is a <span>: a button may only hold phrasing
// content. What a screen reader hears is the button's label (cardLabel).

import {
  type FocusEvent,
  type KeyboardEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react'
import { getApiBase } from '../api'
import {
  type HeroPick,
  cardLabel,
  costText,
  exampleLine,
  leadStop,
  lengthText,
  readyLine,
  stopNames,
} from '../lib/catalogue'
import { closedTodayLine, notOnLine } from '../lib/closedDays'
import { type OccasionKey, OCCASION_LABELS, occasionPicture } from '../lib/occasions'
import { isTopPhotoDone, onTopPhotoDone, topPhotoDone } from '../lib/topPhoto'
import type { Quest, Weekday } from '../types/quest'

/** Where the quest's lead photo comes from. Which of the place's photos it is,
 * the server settles (backend/curated/photos.py). The top of the page and the
 * row ask for the same address, so a quest shown in both is fetched once. */
function leadPhoto(quest: Quest): string {
  const placeId = leadStop(quest)?.place.provider_id
  return placeId
    ? `${getApiBase()}/api/places/photo?place_id=${encodeURIComponent(placeId)}&max_width=800`
    : ''
}

/** The quest's lead photo, or the occasion's own picture when there is none.
 * `wait` holds it back for the photo at the top of the page. */
function QuestPhoto({ quest, wait = false }: { quest: Quest; wait?: boolean }) {
  const src = leadPhoto(quest)
  const [failedSrc, setFailedSrc] = useState<string | null>(null)
  const fallback = !src || failedSrc === src

  return (
    // Decorative: the button's label already says what the quest is.
    <img
      className={fallback ? 'quest-photo quest-photo--fallback' : 'quest-photo'}
      src={wait ? undefined : fallback ? occasionPicture(quest.occasion).photo : src}
      alt=""
      loading="lazy"
      decoding="async"
      onError={() => setFailedSrc(src)}
    />
  )
}

/** The occasion's own picture, for the top of the page when it has no photo of
 * a place to show. */
function OccasionPhoto({ occasion }: { occasion: OccasionKey }) {
  const { photo, focus } = occasionPicture(occasion)
  return (
    <img
      className="quest-photo"
      src={photo}
      style={{ objectPosition: focus }}
      alt=""
      decoding="async"
    />
  )
}

/** Photos that came in during this visit. Back from a plan, they show at once. */
const fetched = new Set<string>()

/** The quest's lead photo at the top of the page. It fades in once all of it is
 * there. */
function HeroPhoto({ quest }: { quest: Quest }) {
  const src = leadPhoto(quest)
  const [state, setState] = useState<'coming' | 'here' | 'failed'>(() =>
    fetched.has(src) ? 'here' : 'coming',
  )
  if (!src || state === 'failed') return <OccasionPhoto occasion={quest.occasion} />
  return (
    <img
      className={state === 'here' ? 'quest-photo' : 'quest-photo quest-photo--coming'}
      src={src}
      alt=""
      decoding="async"
      onLoad={() => {
        fetched.add(src)
        setState('here')
        topPhotoDone()
      }}
      onError={() => {
        setState('failed')
        topPhotoDone()
      }}
    />
  )
}

/** "₹ Cheap". The phone's own font draws the sign: in ours it comes in a file
 * of its own, 134 KB, which held up the photo at the top. */
function Cost({ quest }: { quest: Quest }) {
  return costText(quest)
    .split(/(₹+)/)
    .map((part, i) =>
      part.startsWith('₹') ? (
        <span key={i} className="rupee-sign">
          {part}
        </span>
      ) : (
        part
      ),
    )
}

function StopList({ quest }: { quest: Quest }) {
  return (
    <span className="quest-stops">
      {stopNames(quest).map((name, i) => (
        <span key={i} className="quest-stop">
          <span className="quest-stop-number">{i + 1}</span>
          <span className="quest-stop-name">{name}</span>
        </span>
      ))}
    </span>
  )
}

/** "Not on Mondays", and on that day which stop is shut. */
function QuestDays({ quest, today }: { quest: Quest; today: Weekday }) {
  const notOn = notOnLine(quest)
  if (!notOn) return null
  const shutToday = closedTodayLine(quest, today)
  if (!shutToday) return <span className="curated-quest-days">{notOn}</span>
  return (
    <span className="curated-quest-days curated-quest-days--today">
      <strong>{shutToday}.</strong> {notOn}.
    </span>
  )
}

export function QuestCardButton({
  quest,
  today,
  onOpen,
}: {
  quest: Quest
  today: Weekday
  onOpen: () => void
}) {
  const mayLoad = useSyncExternalStore(onTopPhotoDone, isTopPhotoDone)
  return (
    <button
      type="button"
      className="curated-quest-card"
      aria-label={cardLabel(quest, today)}
      onClick={onOpen}
    >
      <span className="curated-quest-image">
        <QuestPhoto quest={quest} wait={!mayLoad} />
        <span className="curated-quest-occasion-badge">
          {OCCASION_LABELS[quest.occasion]}
        </span>
      </span>
      <span className="curated-quest-body">
        <span className="curated-quest-title">{quest.title}</span>
        {quest.audience_line && (
          <span className="curated-quest-for">{quest.audience_line}</span>
        )}
        <StopList quest={quest} />
        <span className="curated-quest-chips">
          <span className="chip chip--accent">{lengthText(quest)}</span>
          <span className="chip chip--gold">
            <Cost quest={quest} />
          </span>
        </span>
        <QuestDays quest={quest} today={today} />
      </span>
    </button>
  )
}

// ── The plan at the top of the page ──────────────────────────────────────────

/** How long each quest stays up. The CSS fill runs for the same time. */
const SLIDE_MS = 6000
/** How long the track fades out before it jumps from one end to the other. */
const FADE_MS = 180

export type BrowseMethod = 'swipe' | 'arrow' | 'dot' | 'key'

/** Where the rotation was when the visitor left the home page, so coming back
 * in the same visit finds it on the same quest. Memory only, on purpose. */
let remembered: { key: string; index: number; stopped: boolean } | null = null

const reducedMotion = (): boolean =>
  typeof window !== 'undefined' &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches

function startingPoint(key: string, count: number) {
  if (remembered && remembered.key === key && remembered.index < count) {
    return { index: remembered.index, stopped: remembered.stopped }
  }
  return { index: 0, stopped: reducedMotion() }
}

function Icon({ children }: { children: React.ReactNode }) {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden focusable="false">
      {children}
    </svg>
  )
}

/** The plan at the top of the page: one ready-made quest at a time, moving on
 * by itself through the city's quests until the visitor takes over. It holds
 * the same shape while the catalogue loads, and when there is nothing to show.
 *
 * The pattern is the W3C carousel one: the controls come first, a slide that
 * is not showing is hidden from Tab and from screen readers, and the track
 * only announces changes once the visitor has stopped it. */
export function HeroPlan({
  picks,
  loading,
  paused,
  resetKey,
  exampleFrom = null,
  onOpen,
  onBrowse,
}: {
  picks: HeroPick[]
  loading: boolean
  /** The page asks it to hold still, for instance while a sheet is open. */
  paused: boolean
  /** The city. A new one starts the rotation again from the first quest. */
  resetKey: string
  /** The city's name when the visitor is not in it: its quests are then shown
   * as an example, not as ready for today. */
  exampleFrom?: string | null
  onOpen: (quest: Quest, slideNumber: number) => void
  /** The first time the visitor moves the slides themselves. */
  onBrowse: (method: BrowseMethod) => void
}) {
  const count = picks.length
  const multiple = count > 1
  // getQuests() hands over a new array each render: compare what is in it.
  const setKey = `${resetKey}#${picks.map((p) => p.quest.id).join('|')}`

  const [seenKey, setSeenKey] = useState(setKey)
  const [index, setIndex] = useState(() => startingPoint(setKey, count).index)
  const [stopped, setStopped] = useState(() => startingPoint(setKey, count).stopped)
  // The slides that have been on show, which keep their photo.
  const [reached, setReached] = useState<number[]>(() => [
    startingPoint(setKey, count).index,
  ])
  const [fading, setFading] = useState(false)
  const [pageHidden, setPageHidden] = useState(false)
  const [inView, setInView] = useState(true)
  const [touching, setTouching] = useState(false)
  // Keyboard focus came into the carousel from outside it.
  const [keyboardInside, setKeyboardInside] = useState(false)
  const mayLoadNext = useSyncExternalStore(onTopPhotoDone, isTopPhotoDone)
  // The elements themselves, in state: the loading card removes them and the
  // effects below must run again for the new ones.
  const [trackEl, setTrackEl] = useState<HTMLDivElement | null>(null)
  const [frameEl, setFrameEl] = useState<HTMLDivElement | null>(null)

  if (seenKey !== setKey) {
    const start = startingPoint(setKey, count)
    setSeenKey(setKey)
    setIndex(start.index)
    setStopped(start.stopped)
    setReached([start.index])
    setFading(false)
  }

  const trackRef = useRef<HTMLDivElement | null>(null)
  const indexRef = useRef(index)
  const countRef = useRef(count)
  const onBrowseRef = useRef(onBrowse)
  // True while the page itself is moving the track, so a scroll the visitor
  // did not make is not mistaken for a swipe.
  const programmatic = useRef(false)
  const programmaticTimer = useRef(0)
  const fadeTimer = useRef(0)
  const browsed = useRef(false)
  const live = useRef({ key: setKey, index, stopped })

  useEffect(() => {
    indexRef.current = index
    countRef.current = count
    onBrowseRef.current = onBrowse
    live.current = { key: setKey, index, stopped }
  })

  // Leaving the page keeps the place, unless there was nothing to show.
  useEffect(() => {
    const state = live
    return () => {
      if (countRef.current > 0) remembered = state.current
    }
  }, [])

  useEffect(
    () => () => {
      window.clearTimeout(programmaticTimer.current)
      window.clearTimeout(fadeTimer.current)
    },
    [],
  )

  const setTrack = useCallback((el: HTMLDivElement | null) => {
    trackRef.current = el
    setTrackEl(el)
  }, [])

  const scrollToIndex = useCallback((i: number, smooth: boolean) => {
    const track = trackRef.current
    if (!track) return
    programmatic.current = true
    window.clearTimeout(programmaticTimer.current)
    track.scrollTo({
      left: i * track.clientWidth,
      behavior: smooth ? 'smooth' : 'auto',
    })
    programmaticTimer.current = window.setTimeout(
      () => {
        programmatic.current = false
      },
      smooth ? 800 : 100,
    )
  }, [])

  const activate = useCallback((i: number) => {
    indexRef.current = i
    setIndex(i)
    setReached((before) => (before.includes(i) ? before : [...before, i]))
  }, [])

  /** Moves to a slide. A step to the next or previous one scrolls; a jump from
   * one end to the other, or across several, fades instead of rewinding past
   * every card in between. */
  const show = useCallback(
    (target: number) => {
      const from = indexRef.current
      if (countRef.current < 2 || target === from) return
      window.clearTimeout(fadeTimer.current)
      setFading(false)
      activate(target)
      if (reducedMotion()) {
        scrollToIndex(target, false)
      } else if (Math.abs(target - from) === 1) {
        scrollToIndex(target, true)
      } else {
        programmatic.current = true
        window.clearTimeout(programmaticTimer.current)
        setFading(true)
        fadeTimer.current = window.setTimeout(() => {
          scrollToIndex(target, false)
          setFading(false)
        }, FADE_MS)
      }
    },
    [activate, scrollToIndex],
  )

  /** The visitor took over: the rotation stops until they press play. */
  const takeOver = useCallback((method: BrowseMethod) => {
    setStopped(true)
    if (browsed.current) return
    browsed.current = true
    onBrowseRef.current(method)
  }, [])

  const goTo = useCallback(
    (target: number, method: BrowseMethod) => {
      takeOver(method)
      show(target)
    },
    [show, takeOver],
  )
  const step = (by: number) => (indexRef.current + by + countRef.current) % countRef.current

  // A new city or set of quests, or the quests arriving: line the track up.
  useEffect(() => {
    if (trackEl) scrollToIndex(indexRef.current, false)
  }, [setKey, trackEl, scrollToIndex])

  // The track follows the visitor's finger or trackpad, and so do the dots.
  useEffect(() => {
    const track = trackEl
    if (!track) return
    let frame = 0
    const onScroll = () => {
      if (frame) return
      frame = requestAnimationFrame(() => {
        frame = 0
        if (programmatic.current || !track.clientWidth) return
        const at = Math.min(
          countRef.current - 1,
          Math.max(0, Math.round(track.scrollLeft / track.clientWidth)),
        )
        if (at === indexRef.current) return
        activate(at)
        takeOver('swipe')
      })
    }
    const onScrollEnd = () => {
      programmatic.current = false
    }
    track.addEventListener('scroll', onScroll, { passive: true })
    track.addEventListener('scrollend', onScrollEnd)
    // A resize or a turn of the phone changes the width of a slide.
    const watcher =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver(() => scrollToIndex(indexRef.current, false))
    watcher?.observe(track)
    return () => {
      cancelAnimationFrame(frame)
      track.removeEventListener('scroll', onScroll)
      track.removeEventListener('scrollend', onScrollEnd)
      watcher?.disconnect()
    }
  }, [trackEl, activate, takeOver, scrollToIndex])

  useEffect(() => {
    const onChange = () => setPageHidden(document.hidden)
    onChange()
    document.addEventListener('visibilitychange', onChange)
    return () => document.removeEventListener('visibilitychange', onChange)
  }, [])

  // Moving on while it is mostly off screen would show nobody anything.
  useEffect(() => {
    const frame = frameEl
    if (!frame || typeof IntersectionObserver === 'undefined') return
    const watcher = new IntersectionObserver(
      ([entry]) => setInView(entry.intersectionRatio >= 0.6),
      { threshold: [0, 0.6, 1] },
    )
    watcher.observe(frame)
    return () => watcher.disconnect()
  }, [frameEl])

  if (loading) {
    return (
      <div className="hero-carousel">
        <div className="hero-plan hero-plan--loading" role="status">
          <span className="hero-plan-photo" />
          <span className="hero-plan-body">
            <span className="visually-hidden">Loading a ready-made quest</span>
            <span className="hero-plan-bar hero-plan-bar--kicker" aria-hidden />
            <span className="hero-plan-bar hero-plan-bar--title" aria-hidden />
            <span className="hero-plan-bar" aria-hidden />
            <span className="hero-plan-bar" aria-hidden />
            <span className="hero-plan-bar" aria-hidden />
          </span>
        </div>
        <div className="hero-controls hero-controls--reserve" aria-hidden />
      </div>
    )
  }

  // The request failed, or there is no quest to show today.
  if (count === 0) {
    return (
      <div className="hero-carousel">
        <div className="hero-plan hero-plan--empty">
          <span className="hero-plan-photo">
            <OccasionPhoto occasion="friends" />
          </span>
          <span className="hero-plan-body">
            <span className="hero-plan-kicker">What you get</span>
            <span className="hero-plan-title">A few good places, in the right order</span>
            <span className="hero-plan-explain">
              Pick who you're with and where. Your plan comes timed and mapped,
              and you can change any stop you don't fancy.
            </span>
          </span>
        </div>
        <div className="hero-controls hero-controls--reserve" aria-hidden />
      </div>
    )
  }

  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (!multiple || event.altKey || event.ctrlKey || event.metaKey) return
    if (event.key === 'ArrowRight') {
      event.preventDefault()
      goTo(step(1), 'key')
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault()
      goTo(step(-1), 'key')
    }
  }

  const hold = pageHidden || !inView || touching || keyboardInside || paused
  const rotating = multiple && !stopped

  const slides = picks.map((pick, i) => {
    const { quest } = pick
    const active = i === index
    const notOn = notOnLine(quest)
    // Photos are paid for: only the slide on show and the next one ask. The
    // ones this visit already has cost nothing.
    const withPhoto =
      reached.includes(i) ||
      (mayLoadNext && i === (index + 1) % count) ||
      fetched.has(leadPhoto(quest))
    return (
      <div
        key={quest.id}
        className="hero-slide"
        role={multiple ? 'group' : undefined}
        aria-roledescription={multiple ? 'slide' : undefined}
        aria-label={multiple ? `${i + 1} of ${count}` : undefined}
        aria-hidden={multiple && !active ? true : undefined}
      >
        <button
          type="button"
          className="hero-plan-card"
          tabIndex={active ? undefined : -1}
          aria-label={cardLabel(quest, null, {
            withAudience: false,
            when: exampleFrom ? exampleLine(exampleFrom) : readyLine(pick, ', '),
          })}
          onClick={() => onOpen(quest, i + 1)}
        >
          <span className="hero-plan-photo">
            {withPhoto && <HeroPhoto quest={quest} />}
            <span className="curated-quest-occasion-badge">
              {OCCASION_LABELS[quest.occasion]}
            </span>
            {notOn && <span className="hero-plan-days">{notOn}</span>}
          </span>
          <span className="hero-plan-body">
            <span className="hero-plan-kicker">
              {exampleFrom ? exampleLine(exampleFrom) : readyLine(pick)}
            </span>
            <span className="hero-plan-title">{quest.title}</span>
            <StopList quest={quest} />
            <span className="hero-plan-foot">
              <span className="hero-plan-facts">
                {lengthText(quest)} · <Cost quest={quest} />
              </span>
              <span className="hero-plan-open">
                See the plan <span aria-hidden>→</span>
              </span>
            </span>
          </span>
        </button>
      </div>
    )
  })

  const frame = (
    <div className="hero-plan hero-plan--frame" ref={setFrameEl}>
      <div
        ref={setTrack}
        className={fading ? 'hero-track hero-track--fading' : 'hero-track'}
        aria-live={multiple ? (rotating ? 'off' : 'polite') : undefined}
        // The visitor has hold of the track: their scroll is theirs.
        onWheel={() => {
          programmatic.current = false
        }}
        onPointerDown={(event) => {
          if (event.pointerType === 'touch') programmatic.current = false
        }}
      >
        {slides}
      </div>
    </div>
  )

  if (!multiple) {
    return (
      <div className="hero-carousel">
        {frame}
        <div className="hero-controls hero-controls--reserve" aria-hidden />
      </div>
    )
  }

  return (
    <section
      className={hold ? 'hero-carousel hero-carousel--hold' : 'hero-carousel'}
      aria-roledescription="carousel"
      aria-label="Ready-made quests"
      onKeyDown={onKeyDown}
      onFocus={(event: FocusEvent<HTMLElement>) => {
        // Focus arriving from outside by keyboard holds the rotation; a click
        // leaves focus on a button and must not.
        const from = event.relatedTarget as Node | null
        if (
          !event.currentTarget.contains(from) &&
          event.target.matches(':focus-visible')
        ) {
          setKeyboardInside(true)
        }
      }}
      onBlur={(event: FocusEvent<HTMLElement>) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setKeyboardInside(false)
        }
      }}
      onTouchStart={() => setTouching(true)}
      onTouchEnd={() => setTouching(false)}
      onTouchCancel={() => setTouching(false)}
    >
      <div className="hero-controls">
        <button
          type="button"
          className="hero-ctrl hero-ctrl--toggle"
          aria-label={
            rotating ? 'Pause the rotating quests' : 'Play the rotating quests'
          }
          onClick={() => {
            setStopped(rotating)
            setKeyboardInside(false)
          }}
        >
          <Icon>
            {rotating ? (
              <path d="M5 3.5v9M11 3.5v9" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            ) : (
              <path d="M5.5 3.5v9l7-4.5z" fill="currentColor" />
            )}
          </Icon>
        </button>
        <div className="hero-dots">
          {picks.map(({ quest }, i) => {
            const active = i === index
            return (
              <button
                key={quest.id}
                type="button"
                // Previous and next cover the keyboard; the dots are for
                // mouse, touch and screen readers.
                tabIndex={-1}
                className={active ? 'hero-dot hero-dot--active' : 'hero-dot'}
                aria-label={`Show quest ${i + 1} of ${count}: ${quest.title}`}
                aria-current={active ? 'true' : undefined}
                onClick={() => goTo(i, 'dot')}
              >
                <span className="hero-dot-mark">
                  {active &&
                    (rotating ? (
                      <span
                        // New for each slide, so the fill starts from empty.
                        key={`${setKey}:${i}`}
                        className="hero-dot-fill"
                        style={{ animationDuration: `${SLIDE_MS}ms` }}
                        onAnimationEnd={(event) => {
                          if (event.target === event.currentTarget) {
                            show(step(1))
                          }
                        }}
                      />
                    ) : (
                      <span className="hero-dot-fill hero-dot-fill--full" />
                    ))}
                </span>
              </button>
            )
          })}
        </div>
        <button
          type="button"
          className="hero-ctrl hero-ctrl--prev"
          aria-label="Previous quest"
          onClick={() => goTo(step(-1), 'arrow')}
        >
          <Icon>
            <path d="M10 3.5 5.5 8l4.5 4.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </Icon>
        </button>
        <button
          type="button"
          className="hero-ctrl hero-ctrl--next"
          aria-label="Next quest"
          onClick={() => goTo(step(1), 'arrow')}
        >
          <Icon>
            <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </Icon>
        </button>
      </div>
      {frame}
    </section>
  )
}

// The cards of a group vote show the same photo (pages/VotePage.tsx).
export { QuestPhoto }
