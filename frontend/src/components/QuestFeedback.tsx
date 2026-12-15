import { useEffect, useState, useSyncExternalStore } from 'react'
import type { Quest } from '../types/quest'
import { track } from '../lib/analytics'
import { RATING_FACES } from '../lib/ratingFaces'
import {
  FEEDBACK_MESSAGE_MAX,
  RATING_LABELS,
  createQuestFeedbackSender,
  messageLabel,
} from '../lib/questFeedback'

const FAILED_TEXT = "That didn't send. Check your connection and try again."

/** "How's this plan?": five faces, then an optional message. Render it with
 * a key made from the quest's id so each quest gets its own card (not the bare
 * id: the intro beside it uses that). See lib/questFeedback.ts for what is
 * sent and what the browser remembers. */
export function QuestFeedback({ quest }: { quest: Quest }) {
  const [sender] = useState(() =>
    createQuestFeedbackSender(quest, (event, { id, occasion, total_cost_estimate: budget }, state) => {
      if (event === 'rating') {
        track('quest_feedback', { quest_id: id, rating: state.rating, occasion, budget })
      } else {
        // Counted when words arrive, never what they say.
        track('quest_feedback_message', { quest_id: id, rating: state.rating })
      }
    }),
  )
  // A swap changes the places while the card stays: later requests carry them.
  useEffect(() => {
    sender.setQuest(quest)
  }, [sender, quest])
  const snapshot = useSyncExternalStore(sender.subscribe, sender.getSnapshot)
  const { rating, confirmed, phase, confirmedKind } = snapshot

  const [draft, setDraft] = useState(() => confirmed?.message ?? '')
  const saved = confirmed?.message ?? ''
  const sendDisabled = draft.trim() === saved

  let status = ''
  if (phase === 'saving') status = 'Saving…'
  else if (phase === 'failed') status = FAILED_TEXT
  else if (confirmedKind === 'message') status = "Thanks, we've got your message."
  else if (confirmedKind === 'rating') status = "Thanks, we've got your rating."

  return (
    <section className="qp-rate" aria-labelledby="qp-rate-title">
      <h2 className="qp-rate-title" id="qp-rate-title">
        How&apos;s this plan?
      </h2>
      <div className="qp-rate-faces" role="group" aria-labelledby="qp-rate-title">
        {RATING_FACES.map((face, index) => {
          const value = index + 1
          const chosen = rating === value
          return (
            <button
              key={face}
              type="button"
              className={`qp-rate-face${chosen ? ' qp-rate-face--active' : ''}`}
              aria-label={RATING_LABELS[index]}
              aria-pressed={chosen}
              onClick={() => sender.setRating(value)}
            >
              <span aria-hidden="true">{face}</span>
            </button>
          )
        })}
      </div>

      {rating !== null && (
        <div className="qp-rate-message">
          <label className="qp-rate-label" htmlFor="qp-rate-text">
            {messageLabel(rating)} <span className="qp-rate-optional">(optional)</span>
          </label>
          <textarea
            id="qp-rate-text"
            className="qp-rate-text"
            rows={3}
            maxLength={FEEDBACK_MESSAGE_MAX}
            value={draft}
            aria-describedby="qp-rate-privacy"
            onChange={(event) => setDraft(event.target.value)}
          />
          <button
            type="button"
            className="qp-rate-send"
            disabled={sendDisabled}
            onClick={() => sender.sendMessage(draft.trim())}
          >
            Send
          </button>
          <p className="qp-rate-privacy" id="qp-rate-privacy">
            Only our team reads this. Please leave out names and phone numbers.
          </p>
        </div>
      )}

      <div className="qp-rate-foot">
        <p className="qp-rate-status" role="status">
          {status}
        </p>
        {phase === 'failed' && (
          <button type="button" className="qp-rate-retry" onClick={() => sender.retry()}>
            Try again
          </button>
        )}
      </div>
    </section>
  )
}
