import { useEffect, useRef, useState } from 'react'
import { useBackCloses } from '../hooks/useBackCloses'
import { track } from '../lib/analytics'
import {
  newReportId,
  REPORT_MESSAGE_MAX,
  REPORT_REASONS,
  sendReport,
  type ReportKind,
  type ReportReason,
} from '../lib/report'
import { SheetClose, SheetHandle } from './SheetControls'

type Phase = 'idle' | 'sending' | 'sent' | 'failed'

/** "Report this quest" and "Report this page": say what is wrong, add a few
 * words if you like, and it goes to the team. Nothing is sent until Send.
 *
 * Mounted only while open. The report keeps one id for as long as the panel
 * is open, so a retry after a failure can never make a second report. */
export function ReportSheet({
  kind,
  target,
  onClose,
}: {
  kind: ReportKind
  /** The quest's short code, or the page's handle. */
  target: string
  onClose: () => void
}) {
  const [reason, setReason] = useState<ReportReason | null>(null)
  const [message, setMessage] = useState('')
  const [phase, setPhase] = useState<Phase>('idle')
  const [reportId] = useState(newReportId)
  const sheetRef = useRef<HTMLDivElement>(null)
  const mounted = useRef(true)
  const sending = phase === 'sending'

  useBackCloses(true, onClose)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !sending) onClose()
    }
    document.addEventListener('keydown', onKey)
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = previous
    }
  }, [sending, onClose])

  // The keyboard starts inside the panel. The panel itself, never a box: on
  // a touch screen a focused box would raise the keyboard.
  useEffect(() => {
    sheetRef.current?.focus()
  }, [])

  const noun = kind === 'quest' ? 'quest' : 'page'

  const send = async () => {
    if (!reason || sending) return
    setPhase('sending')
    const result = await sendReport({ reportId, kind, target, reason, message })
    if (!mounted.current) return
    if (result === 'sent') {
      // Counts only: never the words, never the target.
      track('report_sent', { kind, reason })
      setPhase('sent')
    } else {
      setPhase('failed')
    }
  }

  // The Send button is gone once the thanks show: the panel takes the focus,
  // so a screen reader reads the new title. Never a button or a box.
  useEffect(() => {
    if (phase === 'sent') sheetRef.current?.focus()
  }, [phase])

  const closeUnlessSending = () => {
    if (!sending) onClose()
  }

  return (
    <>
      <div className="sheet-overlay" aria-hidden onClick={closeUnlessSending} />
      <div
        ref={sheetRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="report-title"
        className="sheet sheet--foot report-sheet"
        data-report-panel={kind}
        tabIndex={-1}
      >
        <SheetHandle className="sheet-handle" onClose={closeUnlessSending} />
        <SheetClose onClose={onClose} disabled={sending} />

        {phase === 'sent' ? (
          <>
            <div className="report-head" data-report-sent>
              <p className="report-eyebrow">REPORT</p>
              <h2 id="report-title" className="report-title">
                Thanks for telling us.
              </h2>
              <p className="report-sub" role="status">
                We'll look at it, and take it down if it breaks our rules.
              </p>
            </div>
            <div className="sheet-foot">
              <button
                type="button"
                className="sheet-submit"
                data-report-done
                onClick={onClose}
              >
                Done
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="report-head">
              <p className="report-eyebrow">REPORT</p>
              <h2 id="report-title" className="report-title">
                Report this {noun}
              </h2>
              <p className="report-sub">
                Tell us what's wrong. We read every report.
              </p>
            </div>

            <div className="sheet-fields">
              <div
                className="report-choices"
                role="radiogroup"
                aria-label={`What's wrong with this ${noun}`}
              >
                {REPORT_REASONS.map((r) => (
                  <label
                    key={r.id}
                    className={`report-choice${reason === r.id ? ' report-choice--on' : ''}`}
                    data-report-reason={r.id}
                  >
                    <input
                      type="radio"
                      name="report-reason"
                      value={r.id}
                      checked={reason === r.id}
                      disabled={sending}
                      onChange={() => setReason(r.id)}
                    />
                    <span className="report-choice-dot" aria-hidden />
                    <span className="report-choice-text">{r.label}</span>
                  </label>
                ))}
              </div>

              <div className="report-words">
                <label htmlFor="report-message">Anything else? (optional)</label>
                <textarea
                  id="report-message"
                  value={message}
                  rows={3}
                  maxLength={REPORT_MESSAGE_MAX}
                  disabled={sending}
                  aria-describedby="report-hint"
                  onChange={(e) => setMessage(e.target.value)}
                />
                <p className="report-words-line">
                  <span id="report-hint">
                    Leave out your own name and phone number.
                  </span>
                  <span className="report-count">
                    {message.length}/{REPORT_MESSAGE_MAX}
                  </span>
                </p>
              </div>
            </div>

            <div className="sheet-foot">
              {phase === 'failed' && (
                <p className="sheet-error" role="alert">
                  Couldn't send your report. Check your connection and try
                  again.
                </p>
              )}
              {!reason && phase !== 'failed' && (
                <p className="sheet-hint report-pick">
                  Pick what's wrong first.
                </p>
              )}
              <button
                type="button"
                className="sheet-submit"
                data-report-send
                disabled={!reason || sending}
                onClick={() => void send()}
              >
                {sending ? 'Sending...' : 'Send report'}
              </button>
            </div>
          </>
        )}
      </div>
    </>
  )
}
