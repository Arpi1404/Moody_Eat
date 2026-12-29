import { Fragment, useEffect, useRef } from 'react'
import type { Budget } from '../lib/planOptions'
import {
  CARDS,
  type CardInfo,
  type Company,
  cardRule,
  settled,
} from '../lib/questCards'
import type { Start } from '../lib/startTime'
import { BudgetField, CompanyField, WhenField } from './PlanFields'
import { QuestCardFace } from './QuestDeck'

/** The card that was picked, at the top of its question. */
export function PickedCard({
  card,
  company,
  hidden,
}: {
  card: CardInfo
  company: Company
  hidden: boolean
}) {
  return (
    <div className="picked-card" hidden={hidden}>
      <QuestCardFace card={card} />
      <div className="picked-card-words">
        <h2 className="picked-card-title">{card.title}</h2>
        <p className="picked-card-rule">{cardRule(card, company)}</p>
      </div>
    </div>
  )
}

/** A card asks only where. When, who and the budget have an answer already,
 * shown in one line until they want to change it. */
export function CardDetails({
  now,
  start,
  company,
  budget,
  open,
  onOpen,
  onStart,
  onCompany,
  onBudget,
}: {
  now: Date
  start: Start
  company: Company
  budget: Budget
  open: boolean
  onOpen: () => void
  onStart: (start: Start) => void
  onCompany: (company: Company) => void
  onBudget: (budget: Budget) => void
}) {
  const fieldsRef = useRef<HTMLDivElement>(null)

  // The button that opened them is gone.
  useEffect(() => {
    if (open) fieldsRef.current?.focus({ preventScroll: true })
  }, [open])

  if (!open) {
    return (
      <p className="card-settled">
        <span>
          {settled(now, start, company, budget).map((part, index) => (
            <Fragment key={part}>
              {index > 0 && ' · '}
              <span className="card-settled-part">{part}</span>
            </Fragment>
          ))}
        </span>
        <button type="button" onClick={onOpen}>
          Change
        </button>
      </p>
    )
  }
  return (
    <div ref={fieldsRef} className="card-details" tabIndex={-1}>
      {/* Its only use for the occasion moves a date's time on New Year's Eve,
          which a card must not do. */}
      <WhenField now={now} occasion="friends" start={start} onChange={onStart} />
      <CompanyField value={company} onChange={(value) => onCompany(value as Company)} />
      <BudgetField value={budget} onChange={onBudget} />
    </div>
  )
}

/** The rest of the cards, for a place where this one cannot be played. */
export function OtherCards({
  card,
  onPick,
}: {
  card: CardInfo
  onPick: (card: CardInfo) => void
}) {
  return (
    <div className="other-cards" role="group" aria-label="Pick another quest">
      {CARDS.filter((other) => other.key !== card.key).map((other) => (
        <button
          key={other.key}
          type="button"
          className="other-card"
          style={{ borderColor: other.deep, background: other.deep }}
          onClick={() => onPick(other)}
        >
          <img src={other.art} alt="" width={860} height={508} />
          <span>{other.title}</span>
        </button>
      ))}
    </div>
  )
}
