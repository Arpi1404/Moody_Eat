import type { OccasionKey } from '../lib/occasions'
import type { PlanLine } from '../lib/planLine'
import { Dumpling } from './Dumpling'

export type PlanChoice = 'cheaper' | 'later' | 'shuffle' | 'more'

const LABELS: Record<PlanChoice, string> = {
  cheaper: 'Cheaper',
  later: 'Later start',
  shuffle: 'Shuffle',
  more: 'More',
}

/** The dumpling's word on a plan, above its map: one line about this plan, and
 * a button for each way to have it different. */
export function PlanCard({
  mood,
  line,
  choices,
  working,
  onChoose,
}: {
  mood: OccasionKey
  line: PlanLine
  /** Empty on a plan that cannot be drawn again: someone else's, or an old one. */
  choices: readonly PlanChoice[]
  /** The button whose new plan is on its way, and what to say until then. */
  working: { choice: PlanChoice; text: string } | null
  onChoose: (choice: PlanChoice) => void
}) {
  return (
    <section
      className={`plan-card${choices.length > 0 ? ' plan-card--choices' : ''}${working ? ' plan-card--working' : ''}`}
      aria-label="About this plan"
    >
      <Dumpling look={working ? 'around' : 'rest'} mood={mood} steam={false} />
      <div className="plan-card-words">
        {/* Stays in its place while a new plan is drawn, unseen, so that the
            page under it does not jump. */}
        <p className="plan-card-line">
          <strong>{line.lead}</strong>
          {line.rest}
          {choices.length > 0 && ' Want it different?'}
        </p>
        <p className="plan-card-working" role="status">
          {working?.text}
        </p>
      </div>
      {choices.length > 0 && (
        <div className="plan-card-choices">
          {choices.map((choice) => (
            <button
              key={choice}
              type="button"
              className={`plan-card-choice${working?.choice === choice ? ' plan-card-choice--on' : ''}`}
              // Not `disabled`, which would take the keyboard off the button.
              aria-disabled={working !== null}
              aria-haspopup={choice === 'more' ? 'dialog' : undefined}
              aria-label={choice === 'more' ? 'More ways to change this plan' : undefined}
              onClick={() => {
                if (!working) onChoose(choice)
              }}
            >
              {LABELS[choice]}
            </button>
          ))}
        </div>
      )}
    </section>
  )
}
