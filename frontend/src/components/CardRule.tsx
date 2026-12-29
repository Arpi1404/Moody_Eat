import type { CSSProperties } from 'react'
import { cardOf, ruleText } from '../lib/questCards'
import type { Quest } from '../types/quest'

/** The rule to play by, on a quest made from a card. */
export function CardRule({ quest }: { quest: Quest }) {
  const card = cardOf(quest.card)
  const rule = ruleText(quest)
  if (!card || !rule) return null
  return (
    <section className="qp-rule" style={{ '--card-deep': card.deep } as CSSProperties}>
      <img src={card.art} alt="" width={860} height={508} decoding="async" />
      <div className="qp-rule-words">
        <h2 className="qp-rule-head">The rule</h2>
        <p className="qp-rule-text">{rule}</p>
      </div>
    </section>
  )
}
