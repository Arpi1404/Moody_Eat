// The team's feedback inbox, /inbox, opened with a private link. Nothing
// public links here. The key is read from storage (see lib/inboxKey.ts) and
// never shown on screen, so a screenshot of this page gives nothing away.
//
// Everything a visitor typed is rendered as plain text by React: never as
// HTML, and never turned into a link. This page makes no analytics calls, and
// index.html keeps its page views out of analytics too.

import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { LoadingState } from '../components/states'
import {
  deleteEntry,
  deleteReport,
  fetchInbox,
  InboxError,
  isDeadKey,
  type Inbox,
  type InboxEntry,
  type InboxReport,
  takeDownReport,
} from '../lib/inboxApi'
import {
  captureKeyFromAddress,
  dropNewKey,
  forgetKeys,
  keepKey,
  newKey,
  storedKey,
} from '../lib/inboxKey'
import {
  averageText,
  contextLine,
  FILTER_TEXT,
  filterEntries,
  isLow,
  isVisited,
  placeLabel,
  placeUrl,
  questPreviewPath,
  summarizeEntries,
  summaryText,
  reportsAfterTakeDown,
  whenText,
  withoutEntry,
  withoutReport,
  type InboxFilter,
} from '../lib/inboxView'
import { RATING_FACES } from '../lib/ratingFaces'
import { RATING_LABELS } from '../lib/questFeedback'
import { reasonLabel } from '../lib/report'
import '../App.css'

type View =
  | { status: 'loading' }
  | { status: 'signed_out' }
  | { status: 'dead'; message: string }
  | { status: 'unreachable'; message: string }
  | { status: 'ready'; inbox: Inbox; key: string; notice?: string }

function failure(err: unknown): View {
  const known = err instanceof InboxError ? err : new InboxError('unavailable')
  return isDeadKey(known)
    ? { status: 'dead', message: known.message }
    : { status: 'unreachable', message: known.message }
}

/** Open the inbox with the newest key this browser has been given, falling
 * back to the one it used before if the new one turns out to be dead. A key is
 * forgotten only when the server says it is dead, never for being offline. */
async function openInbox(): Promise<View> {
  // Normally index.html has done this already; a link opened any other way
  // must not stay in the address bar either.
  captureKeyFromAddress()
  const fresh = newKey()
  if (fresh) {
    try {
      const inbox = await fetchInbox(fresh)
      keepKey(fresh)
      return { status: 'ready', inbox, key: fresh }
    } catch (err) {
      // Anything but a dead key: keep it, so trying again can use it.
      if (!isDeadKey(err)) return failure(err)
      dropNewKey()
      const before = storedKey()
      if (!before || before === fresh) {
        if (before === fresh) forgetKeys()
        return failure(err)
      }
    }
  }
  const key = storedKey()
  if (!key) return { status: 'signed_out' }
  try {
    const inbox = await fetchInbox(key)
    return {
      status: 'ready',
      inbox,
      key,
      notice: fresh
        ? "That link doesn't work any more. This is the inbox this device had already opened."
        : undefined,
    }
  } catch (err) {
    if (isDeadKey(err)) forgetKeys()
    return failure(err)
  }
}

function Face({ rating }: { rating: number }) {
  return (
    <span className="ib-face" aria-hidden>
      {RATING_FACES[rating - 1]}
    </span>
  )
}

function Entry({
  entry,
  confirming,
  deleting,
  error,
  onAsk,
  onKeep,
  onDelete,
}: {
  entry: InboxEntry
  confirming: boolean
  deleting: boolean
  error: string | null
  onAsk: () => void
  onKeep: () => void
  onDelete: () => void
}) {
  const keepRef = useRef<HTMLButtonElement>(null)
  const askRef = useRef<HTMLButtonElement>(null)
  const wasConfirming = useRef(false)

  // The safe choice gets the focus; Keep hands it back to the first button.
  useEffect(() => {
    if (confirming) keepRef.current?.focus()
    else if (wasConfirming.current && !deleting) askRef.current?.focus()
    wasConfirming.current = confirming
  }, [confirming, deleting])

  const context = contextLine(entry)
  const when = whenText(entry.createdAt)
  const preview = questPreviewPath(entry.questId)
  return (
    <li
      className={`ib-entry${isLow(entry) ? ' ib-entry--low' : ''}`}
      aria-busy={deleting}
    >
      <div className="ib-entry-head">
        <Face rating={entry.rating} />
        <strong>{RATING_LABELS[entry.rating - 1]}</strong>
        <span className="ib-score">{entry.rating} of 5</span>
        {isVisited(entry) && <span className="ib-tag">After going</span>}
        {when && (
          <time className="ib-when" dateTime={entry.createdAt}>
            {when}
          </time>
        )}
      </div>
      {entry.message.trim() && <p className="ib-message">{entry.message}</p>}
      {context && <p className="ib-context">{context}</p>}
      {entry.questTitle &&
        (preview ? (
          <p className="ib-quest">
            <Link to={preview}>{entry.questTitle}</Link>
          </p>
        ) : (
          <p className="ib-quest">{entry.questTitle}</p>
        ))}
      {entry.places.length > 0 && (
        <ul className="ib-places" aria-label="Places">
          {entry.places.map((place, index) => (
            <li key={`${place.placeId}-${index}`}>
              <a
                href={placeUrl(place.placeId, place.name)}
                target="_blank"
                rel="noopener noreferrer"
              >
                {placeLabel(place.name, index)}
              </a>
            </li>
          ))}
        </ul>
      )}
      <div className="ib-actions">
        {confirming ? (
          <>
            <span className="ib-ask">Delete for good?</span>
            <button
              type="button"
              className="cm-danger ib-button"
              disabled={deleting}
              onClick={onDelete}
            >
              {deleting ? 'Deleting...' : 'Delete'}
            </button>
            <button
              ref={keepRef}
              type="button"
              className="ib-button"
              disabled={deleting}
              onClick={onKeep}
            >
              Keep
            </button>
          </>
        ) : (
          <button
            ref={askRef}
            type="button"
            className="ib-button"
            aria-label={`Delete this ${RATING_LABELS[entry.rating - 1].toLowerCase()} rating`}
            onClick={onAsk}
          >
            Delete
          </button>
        )}
      </div>
      {error && (
        <p className="ib-error" role="alert">
          {error}
        </p>
      )}
    </li>
  )
}

type ReportAsk = 'delete' | 'take_down'

function ReportRow({
  report,
  asking,
  busy,
  error,
  focusTo,
  onAsk,
  onKeep,
  onTakeDown,
  onDelete,
}: {
  report: InboxReport
  /** Set only by this row's own question ending: which button gets focus. */
  focusTo: { to: 'take_down' | 'delete'; n: number } | null
  asking: ReportAsk | null
  busy: boolean
  error: string | null
  onAsk: (ask: ReportAsk) => void
  onKeep: () => void
  onTakeDown: () => void
  onDelete: () => void
}) {
  const keepRef = useRef<HTMLButtonElement>(null)
  const takeRef = useRef<HTMLButtonElement>(null)
  const deleteRef = useRef<HTMLButtonElement>(null)

  // The safe choice gets the focus when this row asks.
  useEffect(() => {
    if (asking) keepRef.current?.focus()
  }, [asking])

  // And the focus goes back only when this row's own question has ended.
  useEffect(() => {
    if (focusTo) (focusTo.to === 'take_down' ? takeRef : deleteRef).current?.focus()
  }, [focusTo])

  const noun = report.kind === 'quest' ? 'quest' : 'page'
  const path = report.kind === 'quest' ? `/q/${report.target}` : `/by/${report.target}`
  const when = whenText(report.createdAt)
  const gone = report.takenDownAt !== null
  return (
    <li
      className="ib-entry ib-report"
      aria-busy={busy}
      data-report-row={report.reportId}
      data-report-kind={report.kind}
    >
      <div className="ib-entry-head">
        <strong>{reasonLabel(report.reason)}</strong>
        <span className="ib-tag">{report.kind === 'quest' ? 'Quest' : 'Page'}</span>
        {when && (
          <time className="ib-when" dateTime={report.createdAt}>
            {when}
          </time>
        )}
      </div>
      {report.message.trim() && <p className="ib-message">{report.message}</p>}
      <p className="ib-quest">
        <a href={path} target="_blank" rel="noopener noreferrer">
          {path}
        </a>
      </p>
      <div className="ib-actions">
        {asking ? (
          <>
            <span className="ib-ask">
              {asking === 'take_down'
                ? report.kind === 'quest'
                  ? 'Take this quest down for good? Its link stops working.'
                  : 'Take this page down for good? Its address stops working.'
                : 'Delete this report for good?'}
            </span>
            <button
              type="button"
              className="cm-danger ib-button"
              data-report-confirm={asking}
              disabled={busy}
              onClick={asking === 'take_down' ? onTakeDown : onDelete}
            >
              {busy
                ? asking === 'take_down'
                  ? 'Taking down...'
                  : 'Deleting...'
                : asking === 'take_down'
                  ? 'Take it down'
                  : 'Delete'}
            </button>
            <button
              ref={keepRef}
              type="button"
              className="ib-button"
              disabled={busy}
              onClick={onKeep}
            >
              Keep it
            </button>
          </>
        ) : (
          <>
            {gone ? (
              <span className="ib-status" data-report-status="taken_down">
                Taken down
              </span>
            ) : !report.targetExists ? (
              <span className="ib-status" data-report-status="gone">
                Already gone
              </span>
            ) : (
              <button
                ref={takeRef}
                type="button"
                className="cm-danger ib-button"
                data-report-take-down
                aria-label={`Take this ${noun} down`}
                onClick={() => onAsk('take_down')}
              >
                Take it down
              </button>
            )}
            <button
              ref={deleteRef}
              type="button"
              className="ib-button"
              data-report-delete
              onClick={() => onAsk('delete')}
            >
              Delete report
            </button>
          </>
        )}
      </div>
      {error && (
        <p className="ib-error" role="alert">
          {error}
        </p>
      )}
    </li>
  )
}

type InboxUpdate = (inbox: Inbox) => Inbox

function Reports({
  inbox,
  keyValue,
  onKeyDied,
  onChange,
  announce,
  show,
}: {
  inbox: Inbox
  keyValue: string
  onKeyDied: (err: unknown) => void
  onChange: (update: InboxUpdate) => void
  announce: (text: string) => void
  /** Stays true once there have been reports, so the section does not vanish\n   * under the focus when the last one is deleted. */
  show: boolean
}) {
  const [asking, setAsking] = useState<{ id: string; ask: ReportAsk } | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [errorFor, setErrorFor] = useState<{ id: string; text: string } | null>(
    null,
  )
  const [focusTo, setFocusTo] = useState<{
    id: string
    to: 'take_down' | 'delete'
    n: number
  } | null>(null)
  const titleRef = useRef<HTMLHeadingElement>(null)

  if (!show) return null

  const fail = (id: string, err: unknown, fallback: string) => {
    if (isDeadKey(err)) {
      onKeyDied(err)
      return
    }
    const text =
      err instanceof InboxError && err.reason === 'busy' ? err.message : fallback
    setErrorFor({ id, text })
    announce(text)
  }

  const remove = async (id: string) => {
    if (busyId) return
    setBusyId(id)
    setErrorFor(null)
    try {
      await deleteReport(keyValue, id)
      onChange((current) => ({
        ...current,
        reports: withoutReport(current.reports, id),
      }))
      setAsking(null)
      announce('Report deleted.')
      titleRef.current?.focus()
    } catch (err) {
      // After a timeout the server may have deleted it all the same.
      fail(id, err, "Couldn't confirm that was deleted. Try again.")
    } finally {
      setBusyId(null)
    }
  }

  const takeDown = async (id: string) => {
    if (busyId) return
    setBusyId(id)
    setErrorFor(null)
    try {
      const done = await takeDownReport(keyValue, id)
      const stamp = new Date().toISOString()
      onChange((current) => ({
        ...current,
        reports: reportsAfterTakeDown(current.reports, id, stamp),
      }))
      // The button that had the focus is gone.
      setFocusTo({ id, to: 'delete', n: Date.now() })
      setAsking(null)
      announce(done ? 'Taken down.' : 'It was already gone.')
    } catch (err) {
      fail(id, err, "Couldn't confirm that was taken down. Try again.")
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section aria-labelledby="ib-reports-title" data-reports>
      <h2 id="ib-reports-title" className="ib-list-title" ref={titleRef} tabIndex={-1}>
        Reports ({inbox.reports.length}
        {inbox.reportsMore ? '+' : ''})
      </h2>
      <ul className="ib-list">
        {inbox.reports.map((report) => (
          <ReportRow
            key={report.reportId}
            report={report}
            asking={asking?.id === report.reportId ? asking.ask : null}
            busy={busyId === report.reportId}
            error={errorFor?.id === report.reportId ? errorFor.text : null}
            onAsk={(ask) => {
              setErrorFor(null)
              setAsking({ id: report.reportId, ask })
            }}
            focusTo={focusTo?.id === report.reportId ? focusTo : null}
            onKeep={() => {
              setFocusTo({
                id: report.reportId,
                to: asking?.ask ?? 'delete',
                n: Date.now(),
              })
              setAsking(null)
            }}
            onTakeDown={() => void takeDown(report.reportId)}
            onDelete={() => void remove(report.reportId)}
          />
        ))}
      </ul>
      {inbox.reports.length === 0 && <p className="ib-none">No reports left.</p>}
      {inbox.reportsMore && (
        <p className="cm-small">This shows the newest 200 reports.</p>
      )}
    </section>
  )
}

function Summary({ entries, more }: { entries: InboxEntry[]; more: boolean }) {
  const summary = summarizeEntries(entries)
  return (
    <section className="cm-card ib-summary" aria-labelledby="ib-summary-title">
      <h2 id="ib-summary-title">{averageText(summary.average)}</h2>
      <p>{summaryText(summary)}</p>
      <ul className="ib-faces" aria-label="Ratings by face">
        {RATING_FACES.map((face, index) => (
          <li
            key={face}
            aria-label={`${RATING_LABELS[index]}: ${summary.byRating[(index + 1) as 1 | 2 | 3 | 4 | 5]}`}
          >
            <span aria-hidden>{face}</span>
            <strong aria-hidden>
              {summary.byRating[(index + 1) as 1 | 2 | 3 | 4 | 5]}
            </strong>
          </li>
        ))}
      </ul>
      {more && <p className="cm-small">This covers the newest 500 entries.</p>}
    </section>
  )
}

function Ready({
  view,
  onKeyDied,
  onForget,
  onChange,
}: {
  view: Extract<View, { status: 'ready' }>
  onKeyDied: (err: unknown) => void
  onForget: () => void
  onChange: (update: InboxUpdate) => void
}) {
  const { inbox, key } = view
  const [hadReports] = useState(inbox.reports.length > 0)
  const [filter, setFilter] = useState<InboxFilter>('all')
  const [confirming, setConfirming] = useState<string | null>(null)
  const [deleting, setDeleting] = useState<string | null>(null)
  const [errorFor, setErrorFor] = useState<{ id: string; text: string } | null>(
    null,
  )
  const [announcement, setAnnouncement] = useState('')
  const listRef = useRef<HTMLHeadingElement>(null)

  const low = inbox.entries.filter(isLow).length
  const visited = inbox.entries.filter(isVisited).length
  const shown = filterEntries(inbox.entries, filter)

  const remove = async (id: string) => {
    if (deleting) return
    setDeleting(id)
    setErrorFor(null)
    try {
      await deleteEntry(key, id)
      onChange((current) => ({
        ...current,
        entries: withoutEntry(current.entries, id),
      }))
      setConfirming(null)
      setAnnouncement('Deleted.')
      // The entry that had the focus is gone.
      listRef.current?.focus()
    } catch (err) {
      if (isDeadKey(err)) {
        onKeyDied(err)
        return
      }
      // After a timeout the server may have deleted it all the same, so this
      // does not claim it is still there. Deleting it again is harmless.
      const text =
        err instanceof InboxError && err.reason === 'busy'
          ? err.message
          : "Couldn't confirm that was deleted. Try again."
      setErrorFor({ id, text })
      setAnnouncement(text)
    } finally {
      setDeleting(null)
    }
  }

  const reports = (
    <Reports
      inbox={inbox}
      keyValue={key}
      onKeyDied={onKeyDied}
      onChange={onChange}
      announce={setAnnouncement}
      show={hadReports || inbox.reports.length > 0}
    />
  )

  return (
    <>
      {reports}
      {inbox.entries.length === 0 ? (
        <section className="cm-card">
          <p>No feedback yet.</p>
        </section>
      ) : (
        <>
          <Summary entries={inbox.entries} more={inbox.more} />

          <div className="ib-filter" role="group" aria-label="Show">
            <button
              type="button"
              className="ib-chip"
              aria-pressed={filter === 'all'}
              onClick={() => setFilter('all')}
            >
              All ({inbox.entries.length})
            </button>
            <button
              type="button"
              className="ib-chip"
              aria-pressed={filter === 'low'}
              onClick={() => setFilter('low')}
            >
              Low ratings ({low})
            </button>
            <button
              type="button"
              className="ib-chip"
              aria-pressed={filter === 'visited'}
              onClick={() => setFilter('visited')}
            >
              After going ({visited})
            </button>
          </div>

          <h2 className="ib-list-title" ref={listRef} tabIndex={-1}>
            {FILTER_TEXT[filter].title}
          </h2>
          {shown.length === 0 ? (
            <p className="ib-none">{FILTER_TEXT[filter].none}</p>
          ) : (
            <ul className="ib-list">
              {shown.map((entry) => (
                <Entry
                  key={entry.feedbackId}
                  entry={entry}
                  confirming={confirming === entry.feedbackId}
                  deleting={deleting === entry.feedbackId}
                  error={
                    errorFor?.id === entry.feedbackId ? errorFor.text : null
                  }
                  onAsk={() => {
                    setErrorFor(null)
                    setConfirming(entry.feedbackId)
                  }}
                  onKeep={() => setConfirming(null)}
                  onDelete={() => void remove(entry.feedbackId)}
                />
              ))}
            </ul>
          )}
        </>
      )}
      <p className="ib-sr" role="status" aria-live="polite">
        {announcement}
      </p>
      <ForgetLink onForget={onForget} />
    </>
  )
}

function ForgetLink({ onForget }: { onForget: () => void }) {
  return (
    <div className="ib-forget">
      <button type="button" className="cm-forget" onClick={onForget}>
        Forget this link on this device
      </button>
      <p className="cm-small">
        This device stops opening the inbox until you open your private link
        again. Nothing is deleted.
      </p>
    </div>
  )
}

export function InboxPage() {
  const [view, setView] = useState<View>({ status: 'loading' })
  // Goes up to open the inbox again: after a retry or a newly pasted link.
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const before = document.title
    document.title = 'Feedback'
    return () => {
      document.title = before
    }
  }, [])

  useEffect(() => {
    let live = true
    void openInbox().then((next) => {
      if (live) setView(next)
    })
    return () => {
      live = false
    }
  }, [attempt])

  const reopen = useCallback(() => {
    setView({ status: 'loading' })
    setAttempt((n) => n + 1)
  }, [])

  // A link pasted into this tab changes only the "#" part, so no page loads
  // and index.html does not run: take the key off the address bar here.
  useEffect(() => {
    const onHashChange = () => {
      if (captureKeyFromAddress()) reopen()
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [reopen])

  return (
    <main className="cp-page ib-page">
      <div className="cp-inner">
        {view.status === 'loading' && (
          <LoadingState message="Opening the feedback..." />
        )}

        {view.status === 'signed_out' && (
          <section className="cm-card">
            <h1>Feedback</h1>
            <p>This page opens with a private link.</p>
          </section>
        )}

        {view.status === 'dead' && (
          <section className="cm-card" role="alert">
            <h1>That link doesn't work</h1>
            <p>{view.message}</p>
          </section>
        )}

        {view.status === 'unreachable' && (
          <section className="cm-card" role="alert">
            <h1>Can't open the feedback</h1>
            <p>{view.message}</p>
            <button type="button" className="cm-primary" onClick={reopen}>
              Try again
            </button>
          </section>
        )}

        {view.status === 'ready' && (
          <>
            <header className="cp-header">
              <h1>Feedback</h1>
              {view.notice && (
                <p className="cm-notice" role="status">
                  {view.notice}
                </p>
              )}
            </header>
            <Ready
              view={view}
              onChange={(update) =>
                setView((v) =>
                  v.status === 'ready' ? { ...v, inbox: update(v.inbox) } : v,
                )
              }
              onKeyDied={(err) => {
                forgetKeys()
                setView(failure(err))
              }}
              onForget={() => {
                forgetKeys()
                setView({ status: 'signed_out' })
              }}
            />
          </>
        )}
      </div>
    </main>
  )
}

export default InboxPage
