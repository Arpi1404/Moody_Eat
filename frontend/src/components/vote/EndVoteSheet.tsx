import { useState } from 'react'
import { track } from '../../lib/analytics'
import { type Vote, leading, votesText } from '../../lib/vote'
import { Ring } from './VoteParts'
import { VotePanel } from './VotePanel'

/** Where the person who made the vote ends it, on whichever plan they like. */
export function EndVoteSheet({
  vote,
  onEnd,
  onClose,
}: {
  vote: Vote
  onEnd: (choice: number) => Promise<void>
  onClose: () => void
}) {
  // The plan ahead, until they tap one: a vote may still come in.
  const [picked, setPicked] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const ahead = leading(vote)
  const choice = picked ?? ahead

  const end = async () => {
    setBusy(true)
    setProblem('')
    try {
      await onEnd(choice)
      track('vote_ended', { votes: vote.votes, ahead: choice === ahead })
    } catch (err) {
      setBusy(false)
      setProblem((err as Error).message)
    }
  }

  return (
    <VotePanel
      title="Which one is it?"
      text="This ends the vote for everyone."
      onClose={onClose}
      foot={
        <>
          {problem && (
            <p className="sheet-error" role="alert">
              {problem}
            </p>
          )}
          <button type="button" className="sheet-submit" onClick={end} disabled={busy}>
            {busy ? 'Ending the vote…' : 'Go with this one'}
          </button>
        </>
      }
    >
      <div className="vote-options" role="radiogroup" aria-labelledby="vote-panel-title">
        {vote.plans.map(
          ({ id, quest }, index) =>
            quest && (
              <label key={id} className="vote-option" data-on={index === choice}>
                <input
                  type="radio"
                  name="vote-winner"
                  className="visually-hidden"
                  checked={index === choice}
                  onChange={() => setPicked(index)}
                />
                <span className="vote-option-words">
                  <span className="vote-option-title">{quest.title}</span>
                  <span>{votesText(vote.results?.[index].votes ?? 0)}</span>
                </span>
                <Ring on={index === choice} />
              </label>
            ),
        )}
      </div>
    </VotePanel>
  )
}
