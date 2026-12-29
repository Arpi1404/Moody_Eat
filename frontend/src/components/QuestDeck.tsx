import {
  type CSSProperties,
  type RefObject,
  useRef,
  useSyncExternalStore,
} from 'react'
import { track } from '../lib/analytics'
import { CARDS, type CardInfo } from '../lib/questCards'
import { isTopPhotoDone, onTopPhotoDone, topPhotoDone } from '../lib/topPhoto'
import '../deck.css'

const HEARTS = [1, 2, 3, 4, 5]

/** One card, as it looks. Every size on it is a share of its width, which is
 * `--card` in deck.css. For the eye only: what it sits in says what it is. */
export function QuestCardFace({
  card,
  first = false,
  waits = false,
}: {
  card: CardInfo
  /** The picture the rest of the page's pictures wait for. */
  first?: boolean
  /** Not time for its picture yet. */
  waits?: boolean
}) {
  return (
    <span
      className="quest-card"
      data-card={card.key}
      style={{ '--deep': card.deep, '--tint': card.tint } as CSSProperties}
      aria-hidden
    >
      <span className="quest-card-frame">
        <span className="quest-card-paper">
          <span className="quest-card-head">
            <span className="quest-card-tab">{card.number}</span>
            <span className="quest-card-name">
              {card.name[0]}
              <br />
              {card.name[1]}
            </span>
          </span>
          <span className="quest-card-art">
            {!waits && (
              <img
                src={card.art}
                alt=""
                width={860}
                height={508}
                draggable={false}
                fetchPriority={first ? 'high' : undefined}
                onLoad={first ? topPhotoDone : undefined}
                onError={first ? topPhotoDone : undefined}
              />
            )}
          </span>
          <span className="quest-card-rule">{card.printed}</span>
          <span className="quest-card-facts">
            <span>
              <b>TIME</b> 3 hours
            </span>
            <span>
              <b>COST</b> {card.cost}
            </span>
          </span>
        </span>
        <span className="quest-card-foot">
          FRIENDSHIP DAMAGE
          <span className="quest-card-hearts">
            {HEARTS.map((heart) => (
              <span
                key={heart}
                className={`quest-card-heart${heart <= card.damage ? ' quest-card-heart--broken' : ''}`}
              />
            ))}
          </span>
        </span>
      </span>
    </span>
  )
}

/** The cards at the top of the home page: a row to swipe on a phone, side by
 * side on a laptop. */
export function QuestDeck({
  rowRef,
  dealt,
  onPlay,
}: {
  rowRef: RefObject<HTMLDivElement | null>
  /** The cards slide in: not for someone coming back to them. */
  dealt: boolean
  onPlay: (card: CardInfo) => void
}) {
  // Someone who came back is put where they were, which is no swipe.
  const browsed = useRef(!dealt)
  const picturesMayLoad = useSyncExternalStore(onTopPhotoDone, isTopPhotoDone)

  // Counted once the second card is nearer the middle than the first.
  const noteSwipe = () => {
    const row = rowRef.current
    if (!row || browsed.current) return
    const middle = row.scrollLeft + row.clientWidth / 2
    const [first, second] = Array.from(row.children, (child) => {
      const card = child as HTMLElement
      return Math.abs(card.offsetLeft + card.offsetWidth / 2 - middle)
    })
    if (second < first) {
      browsed.current = true
      track('quest_cards_browsed')
    }
  }

  return (
    <div
      ref={rowRef}
      className={`quest-deck${dealt ? ' quest-deck--dealt' : ''}`}
      role="group"
      aria-label="Quests to pick from"
      onScroll={noteSwipe}
      // Not on scroll: the row moves by itself when the cards slide in.
      onPointerDown={topPhotoDone}
    >
      {CARDS.map((card, index) => (
        <button
          key={card.key}
          type="button"
          className="quest-deck-card"
          aria-haspopup="dialog"
          aria-label={`${card.title}. ${card.printed} Play this near me`}
          onClick={(event) => {
            // The row moving up to this one is no swipe.
            if (index > 0) browsed.current = true
            // One that is only half in view is in front when they come back.
            event.currentTarget.scrollIntoView({ block: 'nearest', inline: 'start', behavior: 'smooth' })
            onPlay(card)
          }}
        >
          <QuestCardFace card={card} first={index === 0} waits={index > 0 && !picturesMayLoad} />
          <span className="quest-deck-play" aria-hidden>
            Play this near me →
          </span>
        </button>
      ))}
    </div>
  )
}
