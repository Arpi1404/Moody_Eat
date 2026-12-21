import { type FormEvent, useEffect, useRef, useState } from 'react'
import type { QuestGenerationRequest } from '../types/quest'
import {
  type PlanChange,
  changedFields,
  changedRequest,
  choiceFromRequest,
  resolvePlan,
} from '../lib/planOptions'
import { maxStopsFor } from '../lib/startTime'
import {
  BudgetField,
  MoodField,
  OccasionField,
  StopsField,
  WhenField,
} from './PlanFields'

/** Where the quest is, in words. A "lat,lng" location with no label is the
 * device's position, which is never shown as numbers. */
function areaLabel(request: QuestGenerationRequest): string | null {
  if (request.location_label) return request.location_label
  return /^\s*-?\d+(\.\d+)?\s*,\s*-?\d+(\.\d+)?\s*$/.test(request.location)
    ? null
    : request.location
}

/** "Change plan" on a quest page: the planner's questions again, already
 * answered the way this quest was made. Change any of them and the quest is
 * drawn again for the same area, with no trip back to the home page.
 *
 * `request` is what the quest on screen was generated from. Nothing is
 * searched until the button is pressed: each new plan is a paid search. */
export function ChangePlanSheet({
  request,
  busy,
  error,
  onSubmit,
  onClose,
}: {
  request: QuestGenerationRequest
  /** A new plan is being drawn. */
  busy: boolean
  /** Why the last try failed, if it did. */
  error: string | null
  onSubmit: (next: QuestGenerationRequest, changed: PlanChange[]) => void
  onClose: () => void
}) {
  // Read once, when the sheet opens: the answers this quest was made with.
  const [initial] = useState(() => choiceFromRequest(new Date(), request))
  const [occasion, setOccasion] = useState(initial.occasion)
  const [mood, setMood] = useState(initial.mood)
  const [budget, setBudget] = useState(initial.budget)
  const [stopCount, setStopCount] = useState(initial.stopCount)
  const [startChoice, setStartChoice] = useState(initial.start)
  const sheetRef = useRef<HTMLDivElement>(null)

  // Close on Escape; lock body scroll while the sheet is open.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose()
    }
    document.addEventListener('keydown', onKey)
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = previous
    }
  }, [busy, onClose])

  // The keyboard starts inside the sheet, not on the page behind it.
  useEffect(() => {
    sheetRef.current?.focus()
  }, [])

  // Read from the clock at each render, so a start time that passes while
  // the sheet is open moves on.
  const now = new Date()
  const plan = resolvePlan(now, {
    occasion,
    mood,
    budget,
    stopCount,
    start: startChoice,
  })
  const stopsMax = maxStopsFor(occasion, plan.start.time)
  const changed = changedFields(request, plan.fields)
  const area = areaLabel(request)

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (busy || changed.length === 0) return
    onSubmit(changedRequest(request, plan.fields), changed)
  }

  return (
    <>
      <div
        className="sheet-overlay"
        aria-hidden
        onClick={() => {
          if (!busy) onClose()
        }}
      />
      <div
        ref={sheetRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="change-plan-title"
        className="sheet change-plan-sheet"
        tabIndex={-1}
      >
        <div className="sheet-handle" aria-hidden />
        <button
          type="button"
          className="sheet-close"
          aria-label="Close"
          onClick={onClose}
          disabled={busy}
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

        <div className="change-plan-head">
          <h2 id="change-plan-title" className="change-plan-title">
            Change the plan
          </h2>
          <p className="change-plan-sub">
            {area ? (
              <>
                Still around <strong>{area}</strong>.
              </>
            ) : (
              'Same area.'
            )}{' '}
            Change what you like and we'll draw the quest again.
          </p>
        </div>

        <form className="sheet-fields" onSubmit={handleSubmit}>
          <OccasionField value={occasion} onChange={setOccasion} />
          <MoodField occasion={occasion} value={mood} onChange={setMood} />
          <WhenField now={now} start={plan.start} onChange={setStartChoice} />
          <BudgetField value={budget} onChange={setBudget} />
          <StopsField shown={plan.stops} max={stopsMax} onChange={setStopCount} />

          <button
            type="submit"
            className="sheet-submit"
            disabled={busy || changed.length === 0}
          >
            {busy ? (
              'Finding spots…'
            ) : (
              <>
                Update my quest <span aria-hidden>✦</span>
              </>
            )}
          </button>
          {changed.length === 0 && !busy && (
            <p className="sheet-hint change-plan-hint">
              This is the plan you have now. Change something to draw a new one.
            </p>
          )}
          {error && (
            <p className="sheet-error" role="alert">
              {error}
            </p>
          )}
          <button
            type="button"
            className="change-plan-cancel"
            onClick={onClose}
            disabled={busy}
          >
            Keep this plan
          </button>
        </form>
      </div>
    </>
  )
}
