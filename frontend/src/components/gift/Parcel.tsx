import { type CSSProperties, useId } from 'react'
import { nameSize } from '../../lib/gift'
import '../../gift.css'

/** The bow. Its gradients are named per bow, so that two on one page do not
 * borrow each other's paint. */
export function Bow() {
  const id = `bow${useId().replace(/[^\w-]/g, '')}`
  return (
    <svg className="gift-bow" viewBox="0 0 320 216" aria-hidden="true">
      <defs>
        <linearGradient id={`${id}l`} x1="0" y1="0" x2="1" y2=".55">
          <stop offset="0" className="b-lo" />
          <stop offset=".16" className="b-mid" />
          <stop offset=".4" className="b-hi" />
          <stop offset=".64" className="b-mid" />
          <stop offset="1" className="b-lo" />
        </linearGradient>
        <linearGradient id={`${id}i`} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" className="b-mid" />
          <stop offset=".5" className="b-lo" />
          <stop offset="1" className="b-lo" />
        </linearGradient>
        <linearGradient id={`${id}t`} x1="0" y1="0" x2=".5" y2="1">
          <stop offset="0" className="b-lo" />
          <stop offset=".3" className="b-mid" />
          <stop offset=".6" className="b-hi" />
          <stop offset="1" className="b-mid" />
        </linearGradient>
        <linearGradient id={`${id}k`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" className="b-hi" />
          <stop offset=".5" className="b-mid" />
          <stop offset="1" className="b-lo" />
        </linearGradient>
        <g id={`${id}h`}>
          <path
            d="M152 104C140 134 114 160 74 196l30-3 12 23c30-34 50-70 54-106z"
            fill={`url(#${id}t)`}
          />
          <path
            d="M156 96C132 52 82 8 40 12 6 15-4 56 12 90c18 38 88 34 146 16z"
            fill={`url(#${id}l)`}
          />
          <path
            d="M146 94C122 66 84 38 54 40c-20 2-24 24-14 40 14 22 60 26 106 20z"
            fill={`url(#${id}i)`}
            opacity=".86"
          />
          <path
            d="M150 88C126 48 84 18 46 20"
            fill="none"
            stroke="#fff"
            strokeOpacity=".34"
            strokeWidth="3"
            strokeLinecap="round"
          />
        </g>
      </defs>
      <use href={`#${id}h`} />
      <use href={`#${id}h`} transform="translate(320 0) scale(-1 1)" />
      <path
        d="M138 78c8-9 36-9 44 0 7 10 7 34 0 44-8 9-36 9-44 0-7-10-7-34 0-44z"
        fill={`url(#${id}k)`}
      />
      <path
        d="M148 80c-3 12-3 28 0 40M160 77c-2 14-2 32 0 46M172 80c3 12 3 28 0 40"
        fill="none"
        stroke="#000"
        strokeOpacity=".16"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
    </svg>
  )
}

/** The wrapped present: two halves of paper, the ribbon, the tag and the bow.
 * Given `onUnwrap` it is one big button; without it, a picture. */
export function Parcel({
  to,
  from,
  hint,
  label,
  onUnwrap,
}: {
  /** The big line on the tag. */
  to: string
  /** The line under it; may be empty. */
  from: string
  hint?: string
  /** What the button is called. */
  label?: string
  onUnwrap?: () => void
}) {
  const inside = (
    <>
      <span className="gift-half gift-half--left">
        <i className="gift-core" />
        <i className="gift-face" />
      </span>
      <span className="gift-half gift-half--right">
        <i className="gift-core" />
        <i className="gift-face" />
      </span>
      <span className="gift-ribbon gift-ribbon--left" />
      <span className="gift-ribbon gift-ribbon--right" />
      <span className="gift-ribbon gift-ribbon--up" />
      <span className="gift-ribbon gift-ribbon--down" />
      <span className="gift-tag">
        <svg className="gift-tag-string" viewBox="0 0 70 122" fill="none" aria-hidden="true">
          <path d="M22 2C10 34 26 78 46 112" stroke="#e9dcc3" strokeWidth="2.6" strokeLinecap="round" />
          <path d="M30 2C40 36 44 74 48 112" stroke="#fff7e6" strokeWidth="2.6" strokeLinecap="round" />
        </svg>
        <span className="gift-tag-shadow">
          <span className="gift-tag-card">
            <span className="gift-tag-to" data-long={nameSize(to)}>
              {to}
            </span>
            {from && <span className="gift-tag-from">{from}</span>}
          </span>
        </span>
      </span>
      <Bow />
      {hint && <span className="gift-hint">{hint}</span>}
    </>
  )
  return onUnwrap ? (
    <button type="button" className="gift-wrap" aria-label={label} onClick={onUnwrap}>
      {inside}
    </button>
  ) : (
    <span className="gift-wrap">{inside}</span>
  )
}

// Where each scrap flies to: x, y, turn, extra delay.
const SCRAPS: [number, number, number, number][] = [
  [-150, -190, -300, 0], [-96, -250, 210, 0.03], [-40, -210, -180, 0.05], [36, -262, 260, 0.02],
  [92, -206, -240, 0.06], [148, -170, 300, 0.01], [-170, -40, 220, 0.04], [-120, 60, -260, 0.02],
  [-60, 150, 190, 0.07], [10, 190, -220, 0.05], [70, 140, 250, 0.03], [128, 40, -190, 0.06],
  [172, -60, 280, 0.02], [-24, -120, 160, 0.08], [52, -110, -150, 0.09], [-84, -128, 240, 0.07],
]

export function Scraps() {
  return (
    <span className="gift-scraps" aria-hidden="true">
      {SCRAPS.map(([x, y, r, d], index) => (
        <i
          key={index}
          style={
            { '--x': `${x}px`, '--y': `${y}px`, '--r': `${r}deg`, '--d': `${d}s` } as CSSProperties
          }
        />
      ))}
    </span>
  )
}
