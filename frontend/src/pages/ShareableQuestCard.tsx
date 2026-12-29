import { forwardRef, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { getApiBase } from '../api'
import { budgetLabel, questPriceLabel } from '../lib/budget'
import { leftOutText } from '../lib/leftOut'
import { lengthText } from '../lib/catalogue'
import { OCCASION_LABELS as SHARED_OCCASION_LABELS } from '../lib/occasions'
import { stopLine } from '../lib/questBuild'
import { companyOf, moveText, ruleText } from '../lib/questCards'
import { shownRating } from '../lib/shownRating'
import { pictureDayLine, shownTimes } from '../lib/startTime'
import type { Quest, Stop, StopCategory } from '../types/quest'

const OCCASION_LABELS: Record<string, string> = SHARED_OCCASION_LABELS

const OCCASION_EMOJI: Record<string, string> = {
  date: '🕯️',
  friends: '🥂',
  solo: '🍵',
  family: '🧆',
}

const CATEGORY_LABELS: Record<StopCategory, string> = {
  cafe: 'Café',
  restaurant: 'Restaurant',
  bar: 'Bar',
  activity: 'Activity',
  attraction: 'Attraction',
  other: 'Spot',
}

const CATEGORY_EMOJI: Record<StopCategory, string> = {
  cafe: '☕',
  restaurant: '🍽️',
  bar: '🍸',
  activity: '🎯',
  attraction: '🌆',
  other: '📍',
}

/** "17:30" or "17:30:00" → "5:30 PM"; null when the value isn't a clock time.
 * The backend serializes Python `time` as HH:MM:SS. */
function formatClock(hhmm: string): string | null {
  const match = /^(\d{1,2}):(\d{2})(?::\d{2}(?:\.\d+)?)?$/.exec(hhmm)
  if (!match) return null
  const hours = Number(match[1])
  const minutes = match[2]
  const suffix = hours >= 12 ? 'PM' : 'AM'
  const hour12 = hours % 12 === 0 ? 12 : hours % 12
  return `${hour12}:${minutes} ${suffix}`
}

/** Public host for the CTA, without a leading www. Local dev (including the
 * marketing-card export harness) shows the real domain — an exported PNG
 * must never say "localhost". */
function displayHost(): string {
  const host = window.location.host.replace(/^www\./, '')
  if (host.startsWith('localhost') || host.startsWith('127.')) {
    return 'moodyeat.in'
  }
  return host
}

function ShareableStopThumbnail({ stop }: { stop: Stop }) {
  const [status, setStatus] = useState<'loading' | 'loaded' | 'error'>(
    stop.place.provider_id ? 'loading' : 'error',
  )
  const photoUrl = stop.place.provider_id
    ? `${getApiBase()}/api/places/photo?place_id=${encodeURIComponent(stop.place.provider_id)}&max_width=360`
    : ''

  useEffect(() => {
    if (status !== 'loading') return
    const timeout = window.setTimeout(() => setStatus('error'), 1600)
    return () => window.clearTimeout(timeout)
  }, [status])

  if (!photoUrl || status === 'error') {
    return (
      <div className="share-stop-thumb share-stop-thumb--placeholder">
        <span aria-hidden>{CATEGORY_EMOJI[stop.category] ?? '📍'}</span>
      </div>
    )
  }

  return (
    <div className="share-stop-thumb">
      <img
        src={photoUrl}
        alt=""
        crossOrigin="anonymous"
        onLoad={() => setStatus('loaded')}
        onError={() => setStatus('error')}
      />
    </div>
  )
}

const cutOff = (text: HTMLElement) => text.scrollHeight > text.clientHeight + 1

/** The whole title, as large as its lines allow. */
function fitTitle(title: HTMLElement) {
  title.style.fontSize = ''
  let size = parseFloat(getComputedStyle(title).fontSize)
  while (size > 40 && cutOff(title)) {
    size -= 4
    title.style.fontSize = `${size}px`
  }
}

/** Ends a text that is too long at a word, with "…". The browser's own "…"
 * does not make it into the picture. */
function shorten(text: HTMLElement) {
  const words = (text.textContent ?? '').split(' ')
  while (words.length > 1 && cutOff(text)) {
    words.pop()
    text.textContent = `${words.join(' ').replace(/[\s,.;:–—-]+$/, '')}…`
  }
}

function stopMeta(quest: Quest, stop: Stop): string {
  const parts: string[] = [CATEGORY_LABELS[stop.category] ?? 'Spot']
  const rating = shownRating(quest, stop)
  if (rating != null) parts.push(`★ ${rating.toFixed(1)}`)
  return parts.join('  ·  ')
}

function travelLabel(stop: Stop): string | null {
  if (stop.travel_to_next_minutes == null) return null
  const emoji = stop.travel_mode === 'driving' ? '🚗' : '🚶'
  const verb = stop.travel_mode === 'driving' ? 'drive' : 'walk'
  return `${emoji} ${stop.travel_to_next_minutes} min ${verb}`
}

export const ShareableQuestCard = forwardRef<HTMLDivElement, { quest: Quest }>(
  ({ quest }, ref) => {
    const company = companyOf(quest)
    const occasionLabel = company ?? OCCASION_LABELS[quest.occasion] ?? quest.occasion
    const occasionEmoji = company ? '🃏' : OCCASION_EMOJI[quest.occasion] ?? '✦'
    // Known occasions tint the card's accents; unknown ones keep the
    // terracotta defaults declared on .share-card.
    const occasionClass = OCCASION_LABELS[quest.occasion]
      ? ` share-card--${quest.occasion}`
      : ''
    // Long names, a long title or a creator's own words can push the last
    // stop under the footer. A route that does not fit gets the dense layout,
    // which holds the longest four-stop card.
    const routeRef = useRef<HTMLOListElement | null>(null)
    const [overflowed, setOverflowed] = useState(false)
    // Long quests get a 4th stop; tighten the layout so it still fits.
    const dense = quest.stops.length >= 4 || overflowed
    useLayoutEffect(() => {
      let live = true
      // Reading a size lays the card out, which is what asks for its fonts.
      void routeRef.current?.scrollHeight
      // Measured only once they are in: a stand-in font wraps lines
      // differently and would call for the dense layout when it is not needed.
      void document.fonts.ready.then(() => {
        const route = routeRef.current
        const card = route?.closest('.share-card')
        if (!live || !route || !card) return
        card.querySelectorAll<HTMLElement>('.share-title').forEach(fitTitle)
        // The dense layout comes back here.
        if (!dense && route.scrollHeight > route.clientHeight) {
          setOverflowed(true)
          return
        }
        card
          .querySelectorAll<HTMLElement>(
            '.share-narrative, .share-stop-name, .share-stop-vibe',
          )
          .forEach(shorten)
      })
      return () => {
        live = false
      }
    }, [quest, dense])
    const denseClass = dense ? ' share-card--dense' : ''
    const budget = questPriceLabel(quest) ?? budgetLabel(quest)
    const leftOut = leftOutText(quest)
    const rule = ruleText(quest)
    const intro = rule ?? quest.narrative
    // Moves are longer than why-lines, so they get more lines. Not with a
    // fourth stop added: then only the usual dense layout fits.
    const cardClass = rule && quest.stops.length < 4 ? ' share-card--card' : ''

    return (
      <div ref={ref} className={`share-card${occasionClass}${denseClass}${cardClass}`} aria-hidden>
        <div className="share-glow share-glow--ember" />
        <div className="share-glow share-glow--amber" />
        <div className="share-grain" />
        <div className="share-frame" />

        <header className="share-header">
          <p className="share-brand">
            <span className="share-brand-mark">
              <span />
            </span>
            <span>
              Moody<span className="share-brand-accent">Eat</span>
            </span>
          </p>
          <span className="share-occasion-badge">
            <span aria-hidden>{occasionEmoji}</span>
            {occasionLabel}
          </span>
        </header>

        <section className="share-hero">
          <p className="share-eyebrow">
            {pictureDayLine(
              quest.outing_date,
              quest.stops[0]?.time_block_start,
              new Date(),
              company ? 'quest' : 'food quest',
            )}
          </p>
          <h1 className="share-title">{quest.title}</h1>
          {quest.created_by && (
            <p className="share-byline">Curated by {quest.created_by}</p>
          )}
          {intro && <p className="share-narrative">{intro}</p>}
        </section>

        <ol ref={routeRef} className="share-route">
          {quest.stops.map((stop, index) => {
            const last = index === quest.stops.length - 1
            const clock = formatClock(shownTimes(stop).start)
            const travel = travelLabel(stop)
            const why = moveText(quest, index) ?? stopLine(stop)
            return (
              <li
                key={`${stop.place.provider_id ?? stop.place.name}-${index}`}
                className="share-leg"
              >
                <div className="share-leg-rail">
                  <span className="share-node">{index + 1}</span>
                  {!last && <span className="share-rail-line" />}
                </div>
                <div className={`share-leg-body${last ? ' share-leg-body--last' : ''}`}>
                  <div className="share-stop-row">
                    <div className="share-stop-copy">
                      {clock && <p className="share-stop-time">{clock}</p>}
                      <p className="share-stop-name">{stop.place.name}</p>
                      <p className="share-stop-meta">{stopMeta(quest, stop)}</p>
                      {why && <p className="share-stop-vibe">{why}</p>}
                    </div>
                    <ShareableStopThumbnail stop={stop} />
                  </div>
                  {!last && travel && (
                    <span className="share-travel">{travel}</span>
                  )}
                </div>
              </li>
            )
          })}
        </ol>

        <footer className="share-footer">
          <div className="share-stats">
            <div className="share-stat">
              <span className="share-stat-label">Duration</span>
              <span className="share-stat-value">{lengthText(quest)}</span>
            </div>
            <span className="share-stat-divider" />
            <div className="share-stat">
              <span className="share-stat-label">Budget</span>
              <span className="share-stat-value">{budget}</span>
              {leftOut && <span className="share-stat-extra">{leftOut}</span>}
            </div>
            <span className="share-stat-divider" />
            <div className="share-stat">
              <span className="share-stat-label">Stops</span>
              <span className="share-stat-value">{quest.stops.length}</span>
            </div>
          </div>
          <p className="share-cta">
            Plan yours&nbsp;→&nbsp;<strong>{displayHost()}</strong>
          </p>
        </footer>
      </div>
    )
  },
)

ShareableQuestCard.displayName = 'ShareableQuestCard'
