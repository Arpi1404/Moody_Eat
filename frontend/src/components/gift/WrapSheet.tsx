import { type KeyboardEvent as ReactKeyboardEvent, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useBackCloses } from '../../hooks/useBackCloses'
import { track } from '../../lib/analytics'
import { copyToClipboard } from '../../lib/clipboard'
import {
  GIFT_NAME_MAX,
  GIFT_NOTE_MAX,
  GIFT_PAPERS,
  cleanWrap,
  cutText,
  defaultPaper,
  giftMessage,
  giftWords,
  noteIdeas,
  rise,
} from '../../lib/gift'
import { readDraft, saveDraft } from '../../lib/giftStore'
import { makeGiftUrl } from '../../lib/questShare'
import { whatsAppFromTap } from '../../lib/whatsapp'
import type { Quest } from '../../types/quest'
import { GiftCard } from './GiftCard'
import { GiftScene } from './GiftScene'
import { Parcel } from './Parcel'

/** "Enter" on a phone's keyboard goes on to the next box, or puts it away. */
function onEnter(event: ReactKeyboardEvent<HTMLElement>, nextId?: string) {
  if (event.key !== 'Enter' || event.nativeEvent.isComposing) return
  event.preventDefault()
  if (nextId) document.getElementById(nextId)?.focus()
  else (event.currentTarget as HTMLElement).blur()
}

/** Where the sender wraps a plan. Nothing here is stored on our server until
 * Send or Copy is tapped. */
export function WrapSheet({
  quest,
  opener,
  onClose,
  onSent,
}: {
  quest: Quest
  /** Gets the keyboard back when this closes. */
  opener: HTMLElement | null
  onClose: () => void
  /** Closed because it is on its way: what to tell them. */
  onSent: (message: string) => void
}) {
  const [now] = useState(() => new Date())
  const [draft] = useState(() => readDraft(quest.id))
  const [to, setTo] = useState(draft?.to ?? '')
  const [from, setFrom] = useState(draft?.from ?? '')
  const [note, setNote] = useState(draft?.note ?? '')
  const [paper, setPaper] = useState(() => draft?.paper ?? defaultPaper(quest, now))
  const [surprise, setSurprise] = useState(draft?.surprise ?? false)
  const [trying, setTrying] = useState(false)
  const [linking, setLinking] = useState(false)
  // A link the browser would not copy by itself, waiting for one more tap.
  const [ready, setReady] = useState<string | null>(null)
  const sheet = useRef<HTMLDivElement>(null)
  const tryOut = useRef<HTMLDivElement>(null)
  const open = useRef(true)

  const wrap = cleanWrap({ to, from, note, paper, surprise })
  const tagTo = wrap.to ? `For ${wrap.to}` : 'For you'
  const tagFrom = wrap.from ? `from ${wrap.from}` : ''
  const ideas = noteIdeas(quest.occasion, now, quest.outing_date)
  const left = GIFT_NOTE_MAX - [...note].length

  useBackCloses(true, onClose)
  useBackCloses(trying, () => setTrying(false))

  useEffect(() => {
    saveDraft(quest.id, { to, from, note, paper, surprise })
  }, [quest.id, to, from, note, paper, surprise])

  // The page behind stands still and out of reach while this is up.
  useEffect(() => {
    open.current = true
    const root = document.getElementById('root')
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    if (root) root.inert = true
    sheet.current?.focus({ preventScroll: true })
    return () => {
      open.current = false
      document.body.style.overflow = previous
      if (root) root.inert = false
      opener?.focus({ preventScroll: true })
    }
  }, [opener])

  useEffect(() => {
    if (trying) tryOut.current?.focus({ preventScroll: true })
  }, [trying])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        if (trying) setTrying(false)
        else onClose()
        return
      }
      if (event.key !== 'Tab') return
      // Round and round inside the layer on top.
      const layer = trying ? tryOut.current : sheet.current
      if (!layer) return
      const stops = [...layer.querySelectorAll<HTMLElement>('button, input, textarea, a[href]')]
        .filter((el) => !el.matches(':disabled') && el.getClientRects().length > 0 && !el.closest('[inert]'))
        .filter((el) => getComputedStyle(el).visibility !== 'hidden')
      const first = stops[0]
      const last = stops[stops.length - 1]
      const at = document.activeElement
      if (event.shiftKey && (at === first || at === layer)) {
        event.preventDefault()
        last?.focus()
      } else if (!event.shiftKey && at === last) {
        event.preventDefault()
        first?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [trying, onClose])

  /** Anything changed makes a waiting link out of date. */
  const changed = <T,>(set: (value: T) => void) => (value: T) => {
    set(value)
    setReady(null)
  }

  const tryIt = () => {
    track('gift_tried')
    setTrying(true)
  }

  const sent = (method: 'whatsapp' | 'copy') => {
    track('gift_sent', {
      method,
      paper: wrap.paper,
      surprise: wrap.surprise,
      has_note: Boolean(wrap.note),
      has_name: Boolean(wrap.to || wrap.from),
    })
    track('quest_shared', { quest_id: quest.id, share_method: `gift_${method}` })
  }

  const handleWhatsApp = async () => {
    const whatsApp = whatsAppFromTap()
    setLinking(true)
    const url = await makeGiftUrl(quest, wrap)
    // Closed while the link was being made: a change of mind. A window that is
    // open already still gets its message.
    if (!open.current && !whatsApp.ownWindow) return
    setLinking(false)
    sent('whatsapp')
    whatsApp.send(giftMessage(wrap, url))
    // Left open when WhatsApp takes the page's place: it is here on the way back.
    if (whatsApp.ownWindow && open.current) onSent('Wrapped. Pick who gets it in WhatsApp.')
  }

  const handleCopy = async () => {
    const waiting = ready
    if (!waiting) setLinking(true)
    const url = waiting ?? (await makeGiftUrl(quest, wrap))
    // Closed while the link was being made: a change of mind.
    if (!open.current) return
    const copied = await copyToClipboard(url)
    if (!open.current) return
    setLinking(false)
    if (!copied) {
      // A browser only lets a page copy right after a tap. The link is here
      // now: one more tap does it.
      if (!waiting) setReady(url)
      else window.prompt('Copy this link:', url)
      return
    }
    sent('copy')
    onSent('Link copied.')
  }

  return createPortal(
    <>
      <div
        ref={sheet}
        className="wrap"
        role="dialog"
        aria-modal="true"
        aria-labelledby="wrap-title"
        tabIndex={-1}
        inert={trying}
      >
        <div className="wrap-page">
          <section className="gift wrap-stage" data-paper={paper}>
            <header className="wrap-head">
              <h2 id="wrap-title" className="wrap-title">
                Wrap this plan
              </h2>
              <button type="button" className="wrap-close" aria-label="Close" onClick={onClose}>
                ✕
              </button>
            </header>
            <div className="wrap-look">
              {/* The button beside it does the same for a keyboard. */}
              <div className="wrap-mini" aria-hidden="true" onClick={tryIt}>
                <Parcel to={tagTo} from={tagFrom} />
              </div>
              <div>
                <div className="wrap-papers" role="radiogroup" aria-label="Paper">
                  {GIFT_PAPERS.map((choice) => (
                    <label
                      key={choice.paper}
                      className="gift wrap-paper"
                      data-paper={choice.paper}
                      data-checked={choice.paper === paper}
                    >
                      <input
                        type="radio"
                        name="gift-paper"
                        aria-label={choice.label}
                        checked={choice.paper === paper}
                        onChange={() => changed(setPaper)(choice.paper)}
                      />
                    </label>
                  ))}
                </div>
                <button type="button" className="wrap-try" onClick={tryIt}>
                  Try unwrapping it →
                </button>
              </div>
            </div>
          </section>

          <div className="wrap-form">
            <div className="wrap-names">
              <label className="wrap-field">
                <span className="wrap-label">For</span>
                <input
                  id="wrap-to"
                  className="wrap-input"
                  value={to}
                  placeholder="Their name"
                  autoComplete="off"
                  enterKeyHint="next"
                  onChange={(e) => changed(setTo)(cutText(e.target.value, GIFT_NAME_MAX))}
                  onKeyDown={(e) => onEnter(e, 'wrap-from')}
                />
              </label>
              <label className="wrap-field">
                <span className="wrap-label">From</span>
                <input
                  id="wrap-from"
                  className="wrap-input"
                  value={from}
                  placeholder="Your name"
                  autoComplete="off"
                  enterKeyHint="next"
                  onChange={(e) => changed(setFrom)(cutText(e.target.value, GIFT_NAME_MAX))}
                  onKeyDown={(e) => onEnter(e, 'wrap-note')}
                />
              </label>
            </div>
            <div>
              <label className="wrap-field">
                <span className="wrap-label">A note inside</span>
                <textarea
                  id="wrap-note"
                  className="wrap-input"
                  rows={2}
                  value={note}
                  autoComplete="off"
                  enterKeyHint="done"
                  onChange={(e) => changed(setNote)(cutText(e.target.value, GIFT_NOTE_MAX))}
                  onKeyDown={(e) => onEnter(e)}
                />
              </label>
              {left <= 20 && (
                <small className="wrap-count" aria-live="polite">
                  {left}
                </small>
              )}
              <div className="wrap-ideas">
                {ideas.map((idea) => (
                  <button
                    key={idea}
                    type="button"
                    className="wrap-idea"
                    onClick={() => changed(setNote)(idea)}
                  >
                    {idea}
                  </button>
                ))}
              </div>
            </div>
            <label className="wrap-secret">
              <span>
                <b>Keep the places a surprise</b>
                <small>They see the day, the times and what to expect. Not where.</small>
              </span>
              <input
                type="checkbox"
                checked={surprise}
                onChange={(e) => changed(setSurprise)(e.target.checked)}
              />
            </label>
            {/* A tab of its own: what they typed here is kept nowhere else. */}
            <p className="qp-share-rules">
              By sharing, you agree to our{' '}
              <a href="/terms#sharing-rules" target="_blank" rel="noopener noreferrer">
                rules for shared quests
              </a>.
            </p>
          </div>

          <footer className="wrap-send">
            <button type="button" className="wrap-wa" onClick={handleWhatsApp} disabled={linking}>
              <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 18.2c-1.5 0-3-.4-4.3-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2zm4.7-6.1c-.3-.1-1.5-.8-1.8-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.6.1-1.5-.8-2.5-1.4-3.5-3.1-.3-.5.3-.5.8-1.5.1-.2 0-.3 0-.5l-.8-1.9c-.2-.5-.4-.4-.6-.4h-.5c-.2 0-.5.1-.7.3-.8.9-1 2-.7 3 .7 2.1 2.3 4 4.2 5.2 2.3 1.3 3.2 1.4 4.3 1.2.7-.1 1.5-.6 1.7-1.2.2-.6.2-1.1.2-1.2-.1-.1-.3-.2-.6-.3z" />
              </svg>
              Send on WhatsApp
            </button>
            <button type="button" className="wrap-copy" onClick={handleCopy} disabled={linking}>
              {ready ? 'Tap to copy' : 'Copy link'}
            </button>
          </footer>
        </div>
      </div>

      {trying && (
        <div
          ref={tryOut}
          className="wrap-tryout"
          role="dialog"
          aria-modal="true"
          aria-label="Try unwrapping it"
          tabIndex={-1}
        >
          <button type="button" className="wrap-tryout-close" onClick={() => setTrying(false)}>
            Close
          </button>
          <GiftScene
            paper={wrap.paper}
            to={tagTo}
            from={tagFrom}
            label={`A present for ${wrap.to || 'you'}${wrap.from ? `, from ${wrap.from}` : ''}. Unwrap it.`}
          >
            <GiftCard words={giftWords(quest, wrap, now)} note={wrap.note} from={wrap.from} />
            {/* What they will see, with nothing to tap: this is only a try. */}
            <div className="gift-actions" style={rise(7)}>
              <span className="gift-btn">Tell {wrap.from || 'them'} you're in</span>
              {!wrap.surprise && <span className="gift-link">See the map and details →</span>}
              <span className="gift-link">Wrap one for someone</span>
              <span className="gift-fine">Wrapped with MoodyEat</span>
            </div>
          </GiftScene>
        </div>
      )}
    </>,
    document.body,
  )
}
