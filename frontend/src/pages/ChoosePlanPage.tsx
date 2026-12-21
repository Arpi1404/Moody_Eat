import { useEffect, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { generateQuestOptions } from '../api'
import { QuestPhoto } from '../components/CatalogueQuest'
import { track } from '../lib/analytics'
import { costText, durationText, shortStopName } from '../lib/catalogue'
import { moodLabel } from '../lib/moods'
import {
  type PlanChoiceSet,
  keepPlanChoice,
  keptPlanChoice,
  requestForMore,
  requestForOption,
} from '../lib/planChoice'
import { ideaPicture } from '../lib/pictures'
import { recordQuestPlaces } from '../lib/questHistory'
import { questDayLabel, spokenDayPart, timeLabel } from '../lib/startTime'
import type { QuestOption } from '../types/quest'
import { usePageTitle } from '../hooks/usePageTitle'
import { storeQuest } from '../lib/questStorage'
import '../App.css'

const COUNT_WORDS = ['No plans', 'One plan', 'Two plans', 'Three plans']

/** "Three plans for tomorrow afternoon": what was asked for, in words. */
function heading({ options, request }: PlanChoiceSet): string {
  const count = COUNT_WORDS[options.length] ?? `${options.length} plans`
  const day = questDayLabel(request.start_date, new Date())
  const part = request.start_time ? spokenDayPart(request.start_time) : request.day_part
  if (!part) return count
  if (!day || day === 'Today') {
    return `${count} for ${part === 'night' ? 'tonight' : `this ${part}`}`
  }
  return `${count} for ${day === 'Tomorrow' ? 'tomorrow' : day} ${part}`
}

function PlanOptionCard({
  option,
  onPick,
}: {
  option: QuestOption
  onPick: () => void
}) {
  const { quest } = option
  return (
    <li className="plan-option-item">
      <button type="button" className="plan-option" onClick={onPick}>
        <span className="plan-option-photo">
          <QuestPhoto quest={quest} picture={ideaPicture(option.idea)} eager />
          {option.mood && (
            <span className="curated-quest-occasion-badge">
              {moodLabel(option.mood, quest.occasion)}
            </span>
          )}
        </span>
        <span className="plan-option-body">
          <span className="plan-option-name">{option.name}</span>
          {option.line && <span className="plan-option-line">{option.line}</span>}
          <span className="plan-option-stops">
            {quest.stops.map((stop) => (
              <span key={stop.place.provider_id} className="plan-option-stop">
                <span className="plan-option-time">
                  {timeLabel(stop.time_block_start.slice(0, 5))}
                </span>
                <span className="plan-option-place">
                  {shortStopName(stop.place.name)}
                </span>
              </span>
            ))}
          </span>
          <span className="plan-option-foot">
            <span className="plan-option-facts">
              {durationText(quest.total_duration_minutes)} · {costText(quest)}
            </span>
            <span className="plan-option-go">
              Pick this <span aria-hidden>→</span>
            </span>
          </span>
        </span>
      </button>
    </li>
  )
}

/** Up to three plans, each a different sort of outing, to pick one from. */
export function ChoosePlanPage() {
  usePageTitle('Pick a plan')
  const navigate = useNavigate()
  const { state } = useLocation() as { state: PlanChoiceSet | null }
  const [choice, setChoice] = useState<PlanChoiceSet | null>(
    () => (state?.options?.length ? state : null) ?? keptPlanChoice(),
  )
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    window.scrollTo(0, 0)
  }, [choice])

  // Opened from a bookmark, with nothing to choose from.
  if (!choice) return <Navigate to="/" replace />
  const { options, request } = choice

  const pick = (option: QuestOption, position: number) => {
    const { quest } = option
    track('plan_picked', {
      occasion: quest.occasion,
      mood: option.mood ?? 'none',
      idea: option.idea ?? 'none',
      position: position + 1,
      option_count: options.length,
    })
    recordQuestPlaces(quest)
    storeQuest(quest)
    navigate(`/quest/${quest.id}`, {
      state: {
        quest,
        justCreated: true,
        request: requestForOption(request, option),
        from: '/choose',
        fromLabel: 'your plans',
      },
    })
  }

  const showMore = async () => {
    if (loading) return
    setLoading(true)
    setError(null)
    try {
      const nextRequest = requestForMore(choice, Math.floor(Math.random() * 2 ** 31))
      const nextOptions = await generateQuestOptions(nextRequest)
      track('plans_redrawn', {
        occasion: request.occasion,
        mood: request.mood ?? 'none',
        option_count: nextOptions.length,
      })
      const next = { options: nextOptions, request: nextRequest }
      keepPlanChoice(next)
      setChoice(next)
      // A step back to this page shows what was on it last.
      navigate('/choose', { replace: true, state: next })
    } catch (err) {
      setError(
        err instanceof Error && err.message
          ? err.message
          : "Couldn't draw new plans. Try again.",
      )
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="choose-page">
      <header className="choose-head">
        <h1 className="choose-title">{heading(choice)}</h1>
        <p className="choose-sub">
          {options.length > 1
            ? 'Each is a different sort of outing. Pick the one that feels right. You can still change any stop.'
            : 'This is what we could put together here. You can still change any stop.'}
        </p>
      </header>

      <ul className="plan-options" aria-busy={loading}>
        {options.map((option, position) => (
          <PlanOptionCard
            key={option.quest.id}
            option={option}
            onPick={() => pick(option, position)}
          />
        ))}
      </ul>

      <div className="choose-foot">
        {error && (
          <p className="sheet-error" role="alert">
            {error}
          </p>
        )}
        <button
          type="button"
          className="choose-more"
          onClick={showMore}
          disabled={loading}
        >
          {loading
            ? 'Finding more…'
            : options.length > 1
              ? 'None of these. Show me more'
              : 'Show me another'}
        </button>
        <Link className="choose-restart" to={`/?plan=${request.occasion}`}>
          Change what I asked for
        </Link>
      </div>
    </main>
  )
}
