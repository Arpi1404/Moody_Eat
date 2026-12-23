import type { MouseEvent } from 'react'
import { Link } from 'react-router-dom'
import type { GiftPaper } from '../../lib/gift'
import { Bow } from './Parcel'

function StripInside({ title, text, go }: { title: string; text: string; go: string }) {
  return (
    <>
      <span className="gift-ribbon gift-ribbon--left" />
      <span className="gift-ribbon gift-ribbon--up" />
      <Bow />
      <span className="gift-strip-shadow">
        <span className="gift-strip-tag">
          <span className="gift-strip-title">{title}</span>
          <span className="gift-strip-text">{text}</span>
          <span className="gift-strip-go">{go} →</span>
        </span>
      </span>
    </>
  )
}

/** The strip of wrapping paper on the home page. */
export function GiftBand({
  paper,
  title,
  text,
  onClick,
}: {
  paper: GiftPaper
  title: string
  text: string
  onClick: () => void
}) {
  return (
    <Link to="/gift" className="gift gift-strip gift-strip--home" data-paper={paper} onClick={onClick}>
      <StripInside title={title} text={text} go="Wrap an evening" />
    </Link>
  )
}

/** The same paper under a plan's stops. */
export function GiftPlanStrip({
  paper,
  onClick,
}: {
  paper: GiftPaper
  onClick: (event: MouseEvent<HTMLButtonElement>) => void
}) {
  return (
    <button type="button" className="gift gift-strip gift-strip--card" data-paper={paper} onClick={onClick}>
      <StripInside
        title="Is this for someone?"
        text="Put their name on it. They unwrap it on their phone."
        go="Wrap this plan"
      />
    </button>
  )
}
