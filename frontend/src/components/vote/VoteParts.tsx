// Small pieces both sides of a group vote use.

import { type Face, type VoteResult, faces, whoVoted } from '../../lib/vote'

export function Arrow() {
  return (
    <svg className="vote-arrow" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M3 8h10M9 4l4 4-4 4"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

/** The circle that says whether something is chosen. */
export function Ring({ on, className = '' }: { on: boolean; className?: string }) {
  return (
    <span className={`vote-ring ${className}`} data-on={on} aria-hidden="true">
      <svg viewBox="0 0 14 14" fill="none">
        <path
          d="M2.5 7.4 5.6 10.5 11.6 3.9"
          stroke="currentColor"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  )
}

/** "You", and the first letters of the others who gave a name. */
export function Faces({ who }: { who: Face[] }) {
  if (who.length === 0) return null
  return (
    <span className="vote-faces" aria-hidden="true">
      {who.map((face, index) => (
        <i key={index} data-tone={face.tone} style={{ zIndex: who.length - index }}>
          {face.text}
        </i>
      ))}
    </span>
  )
}

export function Tally({ result, mine }: { result: VoteResult; mine: boolean }) {
  return (
    <>
      <span className="visually-hidden">{whoVoted(result, mine)}</span>
      {result.votes > 0 ? (
        <>
          <Faces who={faces(result, mine, 3)} />
          <span className="vote-number" aria-hidden="true">
            {result.votes}
          </span>
        </>
      ) : (
        <span className="vote-none" aria-hidden="true">
          No votes yet
        </span>
      )}
    </>
  )
}
