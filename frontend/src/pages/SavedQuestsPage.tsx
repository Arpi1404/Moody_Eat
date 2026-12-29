import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { getApiBase } from '../api'
import { useBackCloses } from '../hooks/useBackCloses'
import { useSavedQuests, type SavedQuest } from '../hooks/useSavedQuests'
import { EmptyState, LoadingState } from '../components/states'
import { track } from '../lib/analytics'
import { budgetLabel } from '../lib/budget'
import { leadStop, lengthText } from '../lib/catalogue'
import { OCCASION_LABELS as SHARED_OCCASION_LABELS } from '../lib/occasions'
import { companyOf } from '../lib/questCards'
import '../App.css'

const OCCASION_ICONS: Record<string, string> = {
  date: '🕯️',
  friends: '🥂',
  solo: '🍵',
  family: '🧆',
}

const OCCASION_LABELS: Record<string, string> = SHARED_OCCASION_LABELS

function savedLength(quest: SavedQuest): string | null {
  const minutes = quest.total_duration_minutes
  return minutes && Number.isFinite(minutes) ? lengthText(quest) : null
}

function costLabel(quest: SavedQuest): string | null {
  const cost = quest.total_cost_estimate
  if (cost === 'cheap' || cost === 'mid' || cost === 'splurge') {
    return budgetLabel(quest)
  }
  return null
}

function SavedCardImage({ quest }: { quest: SavedQuest }) {
  const [failed, setFailed] = useState(false)
  const stop = leadStop(quest)
  const placeId = stop?.place.provider_id
  const src = placeId
    ? `${getApiBase()}/api/places/photo?place_id=${encodeURIComponent(placeId)}&max_width=600`
    : ''
  const occIcon = OCCASION_ICONS[quest.occasion] ?? '✦'

  if (!src || failed) {
    return (
      <div className="saved-card-image saved-card-image--fallback" aria-hidden>
        <span>{occIcon}</span>
      </div>
    )
  }

  return (
    <div className="saved-card-image">
      <img
        src={src}
        alt={stop?.place.name ?? quest.title}
        onError={() => setFailed(true)}
      />
    </div>
  )
}

function formatSavedDate(iso: string): string {
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return ''
    return d.toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric',
    })
  } catch {
    return ''
  }
}

export function SavedQuestsPage() {
  const navigate = useNavigate()
  const { savedQuests, removeQuest } = useSavedQuests()
  const [loading, setLoading] = useState(true)
  const [toast, setToast] = useState<string | null>(null)
  const [pendingDelete, setPendingDelete] = useState<string | null>(null)
  useBackCloses(pendingDelete !== null, () => setPendingDelete(null))
  const toastTimer = useRef<number | null>(null)

  useEffect(() => {
    const loadingTimer = window.setTimeout(() => setLoading(false), 200)
    return () => {
      window.clearTimeout(loadingTimer)
      if (toastTimer.current) window.clearTimeout(toastTimer.current)
    }
  }, [])

  const showToast = useCallback((message: string) => {
    setToast(message)
    if (toastTimer.current) window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => setToast(null), 2400)
  }, [])

  const openQuest = useCallback(
    (quest: SavedQuest) => {
      localStorage.setItem(`quest_${quest.id}`, JSON.stringify(quest))
      navigate(`/quest/${quest.id}`, {
        state: { quest, from: '/saved', fromLabel: 'Saved', direct: true },
      })
    },
    [navigate],
  )

  const confirmDelete = useCallback(
    (id: string, title: string) => {
      removeQuest(id)
      track('quest_unsaved', { quest_id: id })
      setPendingDelete(null)
      showToast(`Removed "${title}"`)
    },
    [removeQuest, showToast],
  )

  return (
    <main className="saved-page">
      <header className="saved-header">
        <h1 className="saved-title">My quests</h1>
        <p className="saved-sub">
          {savedQuests.length === 0
            ? 'Quests you save will appear here.'
            : `${savedQuests.length} saved`}
        </p>
      </header>

      {loading ? (
        <LoadingState message="Loading saved quests..." />
      ) : savedQuests.length === 0 ? (
        <EmptyState
          icon="🔖"
          title="No saved quests yet"
          description="Tell us the mood and we'll build your night — 2–3 stops, mapped and timed. Tap Save on any quest and it'll wait for you here."
          cta={<Link to="/">Plan a quest →</Link>}
        />
      ) : (
        <ul className="saved-list">
          {savedQuests.map((quest) => {
            const stopCount = quest.stops.length
            const company = companyOf(quest)
            const occasionIcon = company ? '🃏' : OCCASION_ICONS[quest.occasion] ?? '✦'
            const occasionLabel = company ?? OCCASION_LABELS[quest.occasion] ?? 'Quest'
            const isPending = pendingDelete === quest.id
            const duration = savedLength(quest)
            const cost = costLabel(quest)
            return (
              <li key={quest.id} className="saved-card-wrap">
                <button
                  type="button"
                  className={`saved-card${isPending ? ' saved-card--pending' : ''}`}
                  onClick={() => openQuest(quest)}
                >
                  <SavedCardImage quest={quest} />
                  <div className="saved-card-body">
                    <span className="saved-card-eyebrow">
                      <span className="saved-card-eyebrow-emoji" aria-hidden>
                        {occasionIcon}
                      </span>
                      {occasionLabel}
                    </span>
                    <p className="saved-card-title">{quest.title}</p>
                    <div className="saved-card-chips">
                      {duration && (
                        <span className="chip chip--accent">{duration}</span>
                      )}
                      {cost && <span className="chip chip--gold">{cost}</span>}
                      <span className="chip chip--sage">
                        {stopCount} stop{stopCount === 1 ? '' : 's'}
                      </span>
                    </div>
                    <span className="saved-card-trail" aria-hidden>
                      {Array.from({ length: Math.min(stopCount, 5) }).map((_, i) => (
                        <span
                          key={i}
                          className={`saved-card-dot${i === 0 ? ' saved-card-dot--first' : ''}`}
                        />
                      ))}
                    </span>
                    <p className="saved-card-saved">
                      Saved {formatSavedDate(quest.saved_at)}
                    </p>
                  </div>
                </button>
                <button
                  type="button"
                  className="saved-card-delete"
                  aria-label={`Remove ${quest.title}`}
                  onClick={() => setPendingDelete(quest.id)}
                >
                  <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden>
                    <path
                      d="M2.5 2.5l7 7m0-7l-7 7"
                      stroke="currentColor"
                      strokeWidth="1.6"
                      strokeLinecap="round"
                    />
                  </svg>
                </button>

              </li>
            )
          })}
        </ul>
      )}

      {pendingDelete && (() => {
        const target = savedQuests.find((q) => q.id === pendingDelete)
        if (!target) return null
        return (
          <div
            className="saved-confirm-overlay"
            role="presentation"
            onClick={() => setPendingDelete(null)}
          >
            <div
              role="alertdialog"
              aria-label="Confirm delete"
              className="saved-confirm"
              onClick={(e) => e.stopPropagation()}
            >
              <p className="saved-confirm-text">Remove this quest?</p>
              <div className="saved-confirm-actions">
                <button
                  type="button"
                  className="saved-confirm-btn saved-confirm-btn--cancel"
                  onClick={() => setPendingDelete(null)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="saved-confirm-btn saved-confirm-btn--delete"
                  onClick={() => confirmDelete(target.id, target.title)}
                >
                  Delete
                </button>
              </div>
            </div>
          </div>
        )
      })()}

      {toast && (
        <div className="saved-toast" role="status" aria-live="polite">
          {toast}
        </div>
      )}
    </main>
  )
}

export default SavedQuestsPage
