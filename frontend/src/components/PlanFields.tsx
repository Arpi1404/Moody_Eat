// The planner's questions, one component each: occasion, mood, when, budget and
// how many stops. The home sheet and "Change plan" on a quest page both use them,
// so the two can never ask differently.

import type { Mood } from '../types/quest'
import { MOODS, moodLabel } from '../lib/moods'
import { OCCASIONS, type OccasionKey } from '../lib/occasions'
import {
  BUDGET_OPTIONS,
  DAY_PART_OPTIONS,
  MIN_STOPS,
  type Budget,
} from '../lib/planOptions'
import {
  DAY_PART_START,
  MAX_STOPS,
  type Start,
  dayChoices,
  keepStartValid,
  spokenDayPart,
  startForDayPart,
  timeChoices,
  timeLabel,
} from '../lib/startTime'

export function OccasionField({
  value,
  onChange,
}: {
  value: OccasionKey
  onChange: (occasion: OccasionKey) => void
}) {
  return (
    <div>
      <span className="sheet-field-label">Occasion</span>
      <div className="sheet-pill-row" role="group" aria-label="Occasion">
        {OCCASIONS.map((o) => (
          <button
            key={o.key}
            type="button"
            className={`sheet-pill${value === o.key ? ' sheet-pill--active' : ''}`}
            aria-pressed={value === o.key}
            onClick={() => onChange(o.key)}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  )
}

export function MoodField({
  occasion,
  value,
  onChange,
}: {
  occasion: OccasionKey
  value: Mood
  onChange: (mood: Mood) => void
}) {
  return (
    <div>
      <span className="sheet-field-label">What are you in the mood for?</span>
      <div
        className="sheet-pill-row sheet-pill-row--wrap"
        role="group"
        aria-label="Mood"
      >
        {MOODS.map((mood) => (
          <button
            key={mood}
            type="button"
            className={`sheet-pill${value === mood ? ' sheet-pill--active' : ''}`}
            aria-pressed={value === mood}
            onClick={() => onChange(mood)}
          >
            {moodLabel(mood, occasion)}
          </button>
        ))}
      </div>
    </div>
  )
}

/** A part of the day in one tap, then the day and time. `start` is the start
 * on show, already one that can be had; `now` is the clock it was read at. */
export function WhenField({
  now,
  start,
  onChange,
}: {
  now: Date
  start: Start
  onChange: (start: Start) => void
}) {
  return (
    <div>
      <span className="sheet-field-label">When?</span>
      <div
        className="sheet-pill-row sheet-pill-row--four"
        role="group"
        aria-label="Time of day"
      >
        {DAY_PART_OPTIONS.map((d) => {
          const selected = spokenDayPart(start.time) === d.value
          return (
            <button
              key={d.value}
              type="button"
              className={`sheet-pill${selected ? ' sheet-pill--active' : ''}`}
              aria-pressed={selected}
              title={`Starts ${timeLabel(DAY_PART_START[d.value])}`}
              onClick={() => onChange(startForDayPart(now, start.offset, d.value))}
            >
              {d.label}
            </button>
          )
        })}
      </div>
      <div className="sheet-when-row">
        <select
          className="sheet-select"
          aria-label="Day"
          value={start.offset}
          onChange={(e) =>
            onChange(
              keepStartValid(now, {
                offset: Number(e.target.value),
                time: start.time,
              }),
            )
          }
        >
          {dayChoices(now).map((d) => (
            <option key={d.offset} value={d.offset} disabled={d.disabled}>
              {d.label}
            </option>
          ))}
        </select>
        <select
          className="sheet-select"
          aria-label="Start time"
          value={start.time}
          onChange={(e) => onChange({ offset: start.offset, time: e.target.value })}
        >
          {timeChoices(now, start.offset).map((t) => (
            <option key={t} value={t}>
              {timeLabel(t)}
            </option>
          ))}
        </select>
      </div>
    </div>
  )
}

export function BudgetField({
  value,
  onChange,
}: {
  value: Budget
  onChange: (budget: Budget) => void
}) {
  return (
    <div>
      <span className="sheet-field-label">Budget</span>
      <div className="sheet-pill-row" role="group" aria-label="Budget">
        {BUDGET_OPTIONS.map((b) => (
          <button
            key={b.value}
            type="button"
            className={`sheet-pill${value === b.value ? ' sheet-pill--active' : ''}`}
            aria-pressed={value === b.value}
            onClick={() => onChange(b.value)}
          >
            {b.label}
          </button>
        ))}
      </div>
    </div>
  )
}

/** `shown` is the count on show, already within `max`: the most this plan can
 * hold at its occasion and start time. */
export function StopsField({
  shown,
  max,
  onChange,
}: {
  shown: number
  max: number
  onChange: (stops: number) => void
}) {
  return (
    <div>
      <span className="sheet-field-label">How many stops?</span>
      <div className="sheet-stepper" role="group" aria-label="Number of stops">
        <button
          type="button"
          className="sheet-stepper-btn"
          aria-label="Fewer stops"
          disabled={shown <= MIN_STOPS}
          onClick={() => onChange(Math.max(MIN_STOPS, shown - 1))}
        >
          −
        </button>
        <span className="sheet-stepper-value" aria-live="polite">
          {shown} {shown === 1 ? 'stop' : 'stops'}
        </span>
        <button
          type="button"
          className="sheet-stepper-btn"
          aria-label="More stops"
          disabled={shown >= max}
          onClick={() => onChange(Math.min(max, shown + 1))}
        >
          +
        </button>
      </div>
      {max < MAX_STOPS && (
        <p className="sheet-hint">A family night is three stops at most.</p>
      )}
    </div>
  )
}
