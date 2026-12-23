import { useId } from 'react'
import { Link } from 'react-router-dom'
import { track } from '../lib/analytics'
import {
  type NewYearsEveOccasion,
  newYearsEveCount,
  newYearsEvePath,
  showsNewYearsEveBand,
} from '../lib/newYearsEve'
import '../nye.css'

/** The buttons, by who the night is for. On the home page the planner opens
 * over the page they are on, so the link takes the page's own place in the
 * history, as ✦ does, and Back closes the planner. */
export function NewYearsEveButtons({
  place,
  labels,
}: {
  place: 'page' | 'band'
  labels: Record<NewYearsEveOccasion, string>
}) {
  const now = new Date()
  return (
    <div className="nye-row">
      {(['friends', 'date'] as const).map((occasion) => (
        <Link
          key={occasion}
          className="nye-go"
          to={newYearsEvePath(now, occasion)}
          replace={place === 'band'}
          onClick={() => track('nye_for', { occasion, place })}
        >
          {labels[occasion]}
        </Link>
      ))}
    </div>
  )
}

function Burst({ n }: { n: 1 | 2 | 3 }) {
  return (
    <svg className={`nye-burst nye-burst--${n}`} viewBox="0 0 120 120" aria-hidden="true">
      <path
        d="M76.0 60.0L112.0 60.0M73.9 68.0L92.9 79.0M68.0 73.9L86.0 105.0M60.0 76.0L60.0 98.0M52.0 73.9L34.0 105.0M46.1 68.0L27.1 79.0M44.0 60.0L8.0 60.0M46.1 52.0L27.1 41.0M52.0 46.1L34.0 15.0M60.0 44.0L60.0 22.0M68.0 46.1L86.0 15.0M73.9 52.0L92.9 41.0"
        fill="none"
        stroke="currentColor"
        strokeWidth="4.5"
        strokeLinecap="round"
      />
    </svg>
  )
}

/** The clock at five to midnight and the bursts when it strikes. */
export function NewYearsEveScene() {
  // The page and the band can be on screen in the same moment, while one
  // makes way for the other, and an id belongs to one gradient.
  const id = useId()
  const rim = `${id}rim`
  const face = `${id}face`
  return (
    <>
      <Burst n={1} />
      <Burst n={2} />
      <Burst n={3} />
      <svg className="nye-clock" viewBox="-60 -60 520 290" aria-hidden="true">
        <defs>
          <linearGradient id={rim} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#ffe9b0" />
            <stop offset=".45" stopColor="#dba53c" />
            <stop offset="1" stopColor="#8d6014" />
          </linearGradient>
          <radialGradient id={face} cx=".5" cy=".4" r=".62">
            <stop offset="0" stopColor="#fffdf6" />
            <stop offset="1" stopColor="#f6e3bf" />
          </radialGradient>
        </defs>
        <path className="nye-rays" d="M-7.4 183.7L-29.3 182.0M-1.8 149.7L-42.6 139.5M9.3 117.1L-10.9 108.3M25.6 86.7L-9.7 63.8M46.6 59.5L30.4 44.6M71.9 36.1L46.1 3.0M100.8 17.2L90.3 -2.1M132.3 3.3L118.6 -36.4M165.7 -5.1L162.0 -26.8M200.0 -8.0L200.0 -50.0M234.3 -5.1L238.0 -26.8M267.7 3.3L281.4 -36.4M299.2 17.2L309.7 -2.1M328.1 36.1L353.9 3.0M353.4 59.5L369.6 44.6M374.4 86.7L409.7 63.8M390.7 117.1L410.9 108.3M401.8 149.7L442.6 139.5M407.4 183.7L429.3 182.0" stroke="#f0c469" strokeWidth="3" strokeLinecap="round" />
        <circle cx="200" cy="200" r="196" fill={`url(#${rim})`} />
        <circle cx="200" cy="200" r="183" fill={`url(#${face})`} />
        <path d="M218.2 27.0L217.5 33.9M236.2 29.8L234.7 36.6M253.8 34.5L251.6 41.2M270.8 41.0L267.9 47.4M302.3 59.2L298.2 64.9M316.4 70.7L311.7 75.9M329.3 83.6L324.1 88.3M340.8 97.7L335.1 101.8M359.0 129.2L352.6 132.1M365.5 146.2L358.8 148.4M370.2 163.8L363.4 165.3M373.0 181.8L366.1 182.5M373.0 218.2L366.1 217.5M370.2 236.2L363.4 234.7M365.5 253.8L358.8 251.6M359.0 270.8L352.6 267.9M340.8 302.3L335.1 298.2M329.3 316.4L324.1 311.7M316.4 329.3L311.7 324.1M302.3 340.8L298.2 335.1M270.8 359.0L267.9 352.6M253.8 365.5L251.6 358.8M236.2 370.2L234.7 363.4M218.2 373.0L217.5 366.1M181.8 373.0L182.5 366.1M163.8 370.2L165.3 363.4M146.2 365.5L148.4 358.8M129.2 359.0L132.1 352.6M97.7 340.8L101.8 335.1M83.6 329.3L88.3 324.1M70.7 316.4L75.9 311.7M59.2 302.3L64.9 298.2M41.0 270.8L47.4 267.9M34.5 253.8L41.2 251.6M29.8 236.2L36.6 234.7M27.0 218.2L33.9 217.5M27.0 181.8L33.9 182.5M29.8 163.8L36.6 165.3M34.5 146.2L41.2 148.4M41.0 129.2L47.4 132.1M59.2 97.7L64.9 101.8M70.7 83.6L75.9 88.3M83.6 70.7L88.3 75.9M97.7 59.2L101.8 64.9M129.2 41.0L132.1 47.4M146.2 34.5L148.4 41.2M163.8 29.8L165.3 36.6M181.8 27.0L182.5 33.9" stroke="#a98a55" strokeWidth="1.5" strokeLinecap="round" />
        <path d="M287.0 49.3L275.0 70.1M350.7 113.0L329.9 125.0M350.7 287.0L329.9 275.0M287.0 350.7L275.0 329.9M200.0 374.0L200.0 350.0M113.0 350.7L125.0 329.9M49.3 287.0L70.1 275.0M49.3 113.0L70.1 125.0M113.0 49.3L125.0 70.1" stroke="#7a5a24" strokeWidth="5" strokeLinecap="round" />
        <g className="nye-nums" fill="#22170d" textAnchor="middle">
          <text x="200" y="68">12</text>
          <text x="342" y="214">3</text>
          <text x="58" y="214">9</text>
        </g>
        <path className="nye-hour" d="M200 200V120" stroke="#22170d" strokeWidth="12" strokeLinecap="round" />
        <path className="nye-minute" d="M200 200V80" stroke="#a42a1d" strokeWidth="6.5" strokeLinecap="round" />
        <circle cx="200" cy="200" r="13" fill="#22170d" />
      </svg>
    </>
  )
}

/** The home page's band, in the last days before the night. */
export function NewYearsEveBand() {
  const now = new Date()
  if (!showsNewYearsEveBand(now)) return null
  return (
    <section className="nye nye--band">
      <span className="nye-count">{newYearsEveCount(now)}</span>
      <h2 className="nye-title">New Year’s Eve, sorted.</h2>
      <p className="nye-text">Dinner first, then somewhere to be at midnight.</p>
      <NewYearsEveButtons
        place="band"
        labels={{ friends: 'With friends', date: 'Just us two' }}
      />
      <NewYearsEveScene />
    </section>
  )
}
