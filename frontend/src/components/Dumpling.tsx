import { type ReactNode, useId } from 'react'
import type { OccasionKey } from '../lib/occasions'

/** Where it looks: around, up, or straight at you with the mood's own face. Or
 * nowhere in particular, keeping still. */
export type DumplingLook = 'around' | 'up' | 'mood' | 'rest'

const INK = '#2B1A12'
const EDGE = '#C98B62'
const FOOT = '#E9C6A2'

const line = {
  fill: 'none',
  stroke: INK,
  strokeWidth: 3.4,
  strokeLinecap: 'round',
} as const

const OPEN_EYES = (
  <g className="dumpling-lids">
    <ellipse cx="47" cy="69" rx="4.7" ry="6.3" fill={INK} />
    <ellipse cx="73" cy="69" rx="4.7" ry="6.3" fill={INK} />
    <circle cx="48.9" cy="66.4" r="1.7" fill="#fff" />
    <circle cx="74.9" cy="66.4" r="1.7" fill="#fff" />
  </g>
)
const RAISED_EYES = (
  <g className="dumpling-lids">
    <ellipse cx="48" cy="67" rx="4.7" ry="6.3" fill={INK} />
    <ellipse cx="74" cy="67" rx="4.7" ry="6.3" fill={INK} />
    <circle cx="50.3" cy="63.6" r="1.9" fill="#fff" />
    <circle cx="76.3" cy="63.6" r="1.9" fill="#fff" />
  </g>
)
const HAPPY_EYES = <path d="M41.5 70.5Q47 62.5 52.5 70.5M67.5 70.5Q73 62.5 78.5 70.5" {...line} />
const CALM_EYES = <path d="M41.5 67.5Q47 73.5 52.5 67.5M67.5 67.5Q73 73.5 78.5 67.5" {...line} />

const SMILE = <path d="M54.5 78.5Q60 84.5 65.5 78.5" {...line} strokeWidth={3} />
const OH = <ellipse cx="60" cy="80.5" rx="3" ry="3.4" fill={INK} />
const GRIN = (
  <>
    <path d="M52 77H68Q67.4 88 60 88T52 77Z" fill={INK} />
    <path d="M55.6 84.4Q60 81.4 64.4 84.4Q62.8 88 60 88T55.6 84.4Z" fill="#E2674A" />
  </>
)

const MOOD_FACES: Record<OccasionKey, [eyes: ReactNode, mouth: ReactNode]> = {
  date: [HAPPY_EYES, SMILE],
  friends: [HAPPY_EYES, GRIN],
  solo: [CALM_EYES, SMILE],
  family: [HAPPY_EYES, GRIN],
}

function One({ look, mood, skin }: { look: DumplingLook; mood: OccasionKey; skin: string }) {
  const [eyes, mouth] =
    look === 'mood' ? MOOD_FACES[mood] : look === 'up' ? [RAISED_EYES, OH] : [OPEN_EYES, SMILE]
  return (
    <>
      <ellipse className="dumpling-shadow" cx="60" cy="109" rx="30" ry="4.2" />
      <g className="dumpling-body">
        {mood === 'date' && (
          <path
            className="dumpling-heart"
            d="M96 30c-3.6-5.4-11.6-2.2-9.6 4.4 1.2 3.9 5.6 6.6 9.6 9.6 4-3 8.4-5.7 9.6-9.6 2-6.6-6-9.8-9.6-4.4Z"
            fill="#C7522A"
          />
        )}
        {mood === 'friends' && (
          <path
            className="dumpling-cheer"
            d="M24 26l4.2 9M36.5 16.5l1.5 9.5M14 38.5l8.5 4.8M96 26l-4.2 9M83.5 16.5l-1.5 9.5M106 38.5l-8.5 4.8"
            stroke="#E8B04B"
            strokeWidth="4"
            strokeLinecap="round"
          />
        )}
        <ellipse cx="48" cy="104" rx="8" ry="5" fill={FOOT} />
        <ellipse cx="72" cy="104" rx="8" ry="5" fill={FOOT} />
        {/* The drop from the site's logo, filled and pleated. */}
        <path
          d="M60 13C62.5 25 73 33 84.5 43.5C101 58.5 105.5 83 90 96.5C80 105 40 105 30 96.5C14.5 83 19 58.5 35.5 43.5C47 33 57.5 25 60 13Z"
          fill={`url(#${skin})`}
          stroke={EDGE}
          strokeWidth="2.6"
          strokeLinejoin="round"
        />
        <path
          d="M59 25C55.5 36 47 42 40.5 50.5M61 25C64.5 36 73 42 79.5 50.5M60 27V46.5M57.5 29C54.5 39 51 43.5 49.5 50M62.5 29C65.5 39 69 43.5 70.5 50"
          fill="none"
          stroke="#E3BF9C"
          strokeWidth="2.6"
          strokeLinecap="round"
        />
        <path
          d="M60 9.5C64.5 9.5 66.8 13 65.2 16.4C63.8 19.4 60 21.8 60 21.8S56.2 19.4 54.8 16.4C53.2 13 55.5 9.5 60 9.5Z"
          fill="#FFF3E2"
          stroke={EDGE}
          strokeWidth="2.4"
          strokeLinejoin="round"
        />
        <g fill="#F19C80" opacity={mood === 'date' ? 0.95 : 0.62}>
          <ellipse cx="36.5" cy="78.5" rx="6.2" ry="3.9" />
          <ellipse cx="83.5" cy="78.5" rx="6.2" ry="3.9" />
        </g>
        <g className="dumpling-eyes">{eyes}</g>
        {mouth}
        {mood === 'solo' && (
          <g fill="#5C7148">
            <path
              d="M27 66C25 38 43 27 60 27S95 38 93 66"
              fill="none"
              stroke="#5C7148"
              strokeWidth="5"
              strokeLinecap="round"
            />
            <rect x="19.5" y="60" width="12" height="20" rx="6" />
            <rect x="88.5" y="60" width="12" height="20" rx="6" />
          </g>
        )}
      </g>
    </>
  )
}

/** The site's character: a dumpling fresh out of the steamer. Each occasion
 * gives it something of its own: a heart, a cheer, headphones, a little one. */
export function Dumpling({
  look,
  mood,
  steam = true,
}: {
  look: DumplingLook
  mood: OccasionKey
  /** Without it the picture ends close around the dumpling, to go beside a
   * line of text. */
  steam?: boolean
}) {
  const skin = useId()
  return (
    <svg
      className={`dumpling dumpling--${look} dumpling--${mood}`}
      viewBox={
        steam
          ? `0 0 ${mood === 'family' ? 172 : 120} 150`
          : `12 41 ${mood === 'family' ? 152 : 96} 108`
      }
      aria-hidden
    >
      <defs>
        <radialGradient id={skin} cx="42%" cy="40%" r="75%">
          <stop offset="0" stopColor="#FFFDF8" />
          <stop offset=".62" stopColor="#FFF1DF" />
          <stop offset="1" stopColor="#F5D9B9" />
        </radialGradient>
      </defs>
      {steam && (
        <g className="dumpling-steam" fill="none" stroke="#E8C79F" strokeWidth="3.2" strokeLinecap="round">
          <path d="M46 33c-5.5-5.5 4-8.5-.8-15s3.2-8 1.6-12" />
          <path d="M60 33c-5.5-5.5 4-8.5-.8-15s3.2-8 1.6-12" />
          <path d="M74 33c-5.5-5.5 4-8.5-.8-15s3.2-8 1.6-12" />
        </g>
      )}
      <g transform="translate(0 34)">
        <One look={look} mood={mood} skin={skin} />
        {mood === 'family' && (
          <g className="dumpling-little" transform="translate(104.4 51) scale(.56)">
            <One look={look} mood={mood} skin={skin} />
          </g>
        )}
      </g>
    </svg>
  )
}
