// A present someone was sent (/g/<shortId>), and the one anyone can unwrap to
// see how it works (/gift). The names and the note come from after the "#":
// they stay in this browser (see lib/gift.ts).

import { useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { fetchStoredQuest } from '../api'
import { GiftCard } from '../components/gift/GiftCard'
import { GiftScene } from '../components/gift/GiftScene'
import { track } from '../lib/analytics'
import { type GiftWrap, giftFromHash, giftWords, homeStrip, replyMessage, rise } from '../lib/gift'
import { setGiftIntent } from '../lib/giftStore'
import { decodeQuestFromUrl } from '../lib/questShare'
import type { Quest } from '../types/quest'

/** Each link is its own present: nothing carries over from one to the next. */
export function GiftPage() {
  const { pathname, hash } = useLocation()
  const { shortId } = useParams<{ shortId: string }>()
  return shortId ? (
    <Present key={pathname + hash} shortId={shortId} />
  ) : (
    <Demo key={pathname} />
  )
}

type Plan =
  | { status: 'loading' | 'missing' | 'unreachable' }
  | { status: 'ready'; quest: Quest }

/** Enough of a plan to draw a card from. */
function isPlan(quest: Quest | null): quest is Quest {
  return (
    !!quest &&
    Array.isArray(quest.stops) &&
    quest.stops.length > 0 &&
    quest.stops.every(
      (stop) =>
        typeof stop?.place?.name === 'string' &&
        /^\d{1,2}:\d{2}/.test(stop.time_block_start ?? ''),
    )
  )
}

async function loadPlan(shortId: string, payload: string | null): Promise<Plan> {
  try {
    // "x" stands for a plan that travels in the link itself.
    if (!payload && !/^[a-z0-9]{4,16}$/i.test(shortId)) return { status: 'missing' }
    const quest = payload
      ? await decodeQuestFromUrl(payload)
      : await fetchStoredQuest(shortId)
    return isPlan(quest) ? { status: 'ready', quest } : { status: 'missing' }
  } catch (err) {
    const status = (err as { status?: number }).status
    const gone = status !== undefined && status >= 400 && status < 500 && status !== 429
    return { status: gone ? 'missing' : 'unreachable' }
  }
}

function Present({ shortId }: { shortId: string }) {
  const { pathname, hash } = useLocation()
  const [{ wrap, questPayload }] = useState(() => giftFromHash(hash))
  const [now] = useState(() => new Date())
  const [plan, setPlan] = useState<Plan>({ status: 'loading' })
  const [tries, setTries] = useState(0)

  useEffect(() => {
    let cancelled = false
    void loadPlan(shortId, questPayload).then((next) => {
      if (!cancelled) setPlan(next)
    })
    return () => {
      cancelled = true
    }
  }, [shortId, questPayload, tries])

  return (
    <main>
      <GiftScene
        paper={wrap.paper}
        to={wrap.to ? `For ${wrap.to}` : 'For you'}
        from={wrap.from ? `from ${wrap.from}` : ''}
        label={`A present for ${wrap.to || 'you'}${wrap.from ? `, from ${wrap.from}` : ''}. Unwrap it.`}
        remember={pathname + hash}
        focusKey={plan.status}
        onUnwrap={() => track('gift_unwrapped', { surprise: wrap.surprise })}
      >
        {plan.status === 'ready' ? (
          <GiftCard words={giftWords(plan.quest, wrap, now)} note={wrap.note} from={wrap.from} />
        ) : (
          <Empty status={plan.status} wrap={wrap} />
        )}
        {plan.status !== 'loading' && (
          <div className="gift-actions" style={rise(plan.status === 'ready' ? 7 : 3)}>
            {plan.status === 'ready' && (
              <>
                <a
                  className="gift-btn"
                  href={`https://wa.me/?text=${encodeURIComponent(replyMessage(plan.quest, wrap, now))}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={() => track('gift_reply_tapped')}
                >
                  {wrap.from ? `Tell ${wrap.from} you're in` : "Say you're in"}
                </a>
                {!wrap.surprise && (
                  <Link
                    className="gift-link"
                    to={shortId === 'x' ? `/quest/${plan.quest.id}` : `/q/${shortId}`}
                    state={{
                      quest: plan.quest,
                      from: pathname + hash,
                      fromLabel: 'your gift',
                      direct: true,
                      gift: true,
                    }}
                    onClick={() => track('gift_plan_opened')}
                  >
                    See the map and details →
                  </Link>
                )}
              </>
            )}
            {plan.status === 'unreachable' && (
              <button
                type="button"
                className="gift-btn"
                onClick={() => {
                  setPlan({ status: 'loading' })
                  setTries((n) => n + 1)
                }}
              >
                Try again
              </button>
            )}
            <Link className="gift-link" to="/gift" onClick={() => track('gift_make_own_tapped')}>
              Wrap one for someone
            </Link>
            <Link className="gift-fine" to="/">
              Wrapped with MoodyEat
            </Link>
          </div>
        )}
      </GiftScene>
    </main>
  )
}

/** The card when there is no plan to put on it, yet or at all. */
function Empty({ status, wrap }: { status: 'loading' | 'missing' | 'unreachable'; wrap: GiftWrap }) {
  return (
    <article className="gift-card" style={rise(0)}>
      {status === 'loading' ? (
        <p className="gift-when" role="status" tabIndex={-1} data-gift-focus>
          Getting it out of the box…
        </p>
      ) : (
        <>
          <h1 className="gift-headline" style={rise(1)} tabIndex={-1} data-gift-focus>
            {status === 'missing' ? 'Nothing inside.' : "We can't reach the plan right now."}
          </h1>
          {status === 'missing' && (
            <p className="gift-when" style={rise(2)}>
              The link was cut short, or this one was taken back. Ask {wrap.from || 'them'} to send
              it again.
            </p>
          )}
        </>
      )}
    </article>
  )
}

const STEPS = [
  ['Say where and when', 'We plan it: real places, in order, timed.'],
  ['Wrap it', 'Their name, a note, the paper you like.'],
  ['Send it', 'They unwrap it on their phone.'],
]

const WHO = [
  ['My date', 'date'],
  ['A friend', 'friends'],
  ['Family', 'family'],
] as const

function Demo() {
  const [paper] = useState(() => homeStrip(new Date()).paper)
  return (
    <main>
      <GiftScene
        paper={paper}
        to="For someone you like"
        from="from you"
        label="A present for someone you like, from you. Unwrap it."
        remember="/gift"
        onUnwrap={() => track('gift_demo_unwrapped')}
      >
        <article className="gift-card" style={rise(0)}>
          <p className="gift-eyebrow" style={rise(1)}>
            Forgot a present?
          </p>
          <h1 className="gift-headline" style={rise(2)} tabIndex={-1} data-gift-focus>
            Give them an evening.
          </h1>
          <p className="gift-when" style={rise(3)}>
            You just unwrapped one. Here is how to send yours.
          </p>
          <ol className="gift-stops" style={rise(4)}>
            {STEPS.map(([name, detail], index) => (
              <li key={name} className="gift-stop gift-stop--step">
                <span className="gift-stop-time">{index + 1}</span>
                <span>
                  <span className="gift-stop-name">{name}</span>
                  <span className="gift-stop-kind">{detail}</span>
                </span>
              </li>
            ))}
          </ol>
        </article>
        <div className="gift-actions" style={rise(6)}>
          <p className="gift-who">Who is it for?</p>
          <div className="gift-who-row">
            {WHO.map(([label, occasion]) => (
              <Link
                key={occasion}
                className="gift-btn"
                to={`/?plan=${occasion}`}
                onClick={() => {
                  setGiftIntent(true)
                  track('gift_demo_for', { occasion })
                }}
              >
                {label}
              </Link>
            ))}
          </div>
          <span className="gift-fine">The plan is free. The evening is on you.</span>
        </div>
      </GiftScene>
    </main>
  )
}
