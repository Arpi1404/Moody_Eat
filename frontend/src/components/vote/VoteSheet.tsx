import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { generateQuest } from '../../api'
import { useCityQuests } from '../../hooks/useCityQuests'
import { useSavedQuests } from '../../hooks/useSavedQuests'
import { track } from '../../lib/analytics'
import { stopNames } from '../../lib/catalogue'
import { nearestCity } from '../../lib/cities'
import { copyToClipboard } from '../../lib/clipboard'
import { getRecentPlaceIds, recordQuestPlaces } from '../../lib/questHistory'
import { readEditedQuest, samePlan } from '../../lib/questStorage'
import { TooManyQuestsError } from '../../lib/tooManyQuests'
import {
  MAX_PLANS,
  closingLabel,
  closingTime,
  forVote,
  inviteMessage,
  otherPlans,
  priceEach,
  readyMade,
  sharedDay,
  startLabel,
} from '../../lib/vote'
import { VoteError, startVote } from '../../lib/voteApi'
import { keepSecret, keptPlans, newSecret } from '../../lib/voteStore'
import { whatsAppFromTap } from '../../lib/whatsapp'
import type { Quest, QuestGenerationRequest } from '../../types/quest'
import { ChatIcon } from '../ShareIcons'
import { Arrow, Ring } from './VoteParts'
import { VotePanel } from './VotePanel'
import '../../vote.css'

/** The most places a request may ask to stay away from (backend/models.py). */
const MAX_AVOIDED = 30

/** Where a plan is put to the group, next to one or two others: those this
 * browser has already, then a new one, or the ready-made ones of its city when
 * there is nothing to build a new one from. Nothing is stored on our server
 * until Send or Copy is tapped, and nothing is searched for until Build is. */
export function VoteSheet({
  quest,
  request,
  onClose,
  onMade,
}: {
  quest: Quest
  /** What this plan was built from, while that is known. */
  request: QuestGenerationRequest | null
  onClose: () => void
  /** There is a vote now, and its link is on its way. */
  onMade: (code: string, sent: 'whatsapp' | 'copied' | 'by-hand') => void
}) {
  const { savedQuests } = useSavedQuests()
  const [mine, setMine] = useState(() => {
    // A saved plan that was changed since is what they changed it to.
    const saved = savedQuests.map((plan) => readEditedQuest(plan.id) ?? plan)
    return [quest, ...otherPlans(quest, saved, keptPlans())]
  })
  const ofCity = useCityQuests(request ? null : nearestCity(quest.stops[0].place))
  const plans = [...mine, ...readyMade(mine, ofCity ?? [])]
  const [picked, setPicked] = useState([quest.id])
  const [all, setAll] = useState(false)
  // As many as leave the line that shows the rest in sight.
  const [first] = useState(() => (window.innerHeight < 700 ? 3 : 4))
  const [busy, setBusy] = useState<'building' | 'sending' | null>(null)
  const [problem, setProblem] = useState('')
  // Made already for these plans. The browser would not copy its link by
  // itself: one more tap does it.
  const [made, setMade] = useState<{ code: string; url: string; text: string } | null>(null)
  const open = useRef(true)

  useEffect(() => {
    open.current = true
    return () => {
      open.current = false
    }
  }, [])

  const now = new Date()
  const isIn = (plan: Quest) => picked.includes(plan.id)
  const chosen = plans.filter(isIn)
  const enough = chosen.length > 1
  const full = chosen.length >= MAX_PLANS
  const nothingElse = plans.length === 1 && !request && ofCity !== null
  // What they picked stays in sight.
  const shown = all ? plans : plans.filter((plan, at) => at < first || isIn(plan))

  /** A plan as the group would see it, next to the others that are in. */
  const asSent = (plan: Quest): Quest => {
    const together = isIn(plan) ? chosen : [...chosen, plan]
    return forVote(together, now)[together.indexOf(plan)]
  }

  const pick = (plan: Quest) => {
    setMade(null)
    setProblem('')
    setPicked(isIn(plan) ? picked.filter((id) => id !== plan.id) : [...picked, plan.id])
  }

  const build = async () => {
    if (!request) return
    setBusy('building')
    setProblem('')
    try {
      const avoid = plans.flatMap((plan) => plan.stops.map((stop) => stop.place.provider_id))
      const next = await generateQuest({
        ...request,
        variety_seed: Math.floor(Math.random() * 2 ** 31),
        exclude_place_ids: [...new Set([...avoid, ...getRecentPlaceIds()])]
          .filter(Boolean)
          .slice(0, MAX_AVOIDED),
      })
      const fresh = next.stops.length > 0 && !plans.some((plan) => samePlan(plan, next))
      track('vote_plan_built', { fresh })
      if (fresh) {
        recordQuestPlaces(next)
        try {
          localStorage.setItem(`quest_${next.id}`, JSON.stringify(next))
        } catch {
          // Kept in this panel only, that's all.
        }
      }
      if (!open.current) return
      if (!fresh) {
        setProblem("We couldn't find a different plan around here.")
        return
      }
      // After what is in already, so that it is in sight.
      const at = mine.reduce((after, plan, index) => (isIn(plan) ? index + 1 : after), 0)
      setMine([...mine.slice(0, at), next, ...mine.slice(at)])
      setPicked([...picked, next.id])
      setMade(null)
    } catch (err) {
      if (!open.current) return
      setProblem(
        err instanceof TooManyQuestsError
          ? err.message
          : "Couldn't build another one. Try again.",
      )
    } finally {
      setBusy(null)
    }
  }

  const make = async () => {
    if (made) return made
    const at = new Date()
    const ready = forVote(chosen, at)
    const closesAt = closingTime(ready, at)
    const secret = newSecret()
    const code = await startVote(ready, closesAt, secret)
    keepSecret(code, secret)
    const url = `${window.location.origin}/v/${code}`
    const vote = { code, url, text: inviteMessage(sharedDay(ready), closesAt, url, at) }
    if (open.current) setMade(vote)
    return vote
  }

  const sent = (method: 'whatsapp' | 'copy') =>
    track('vote_sent', { again: false, method, plans: chosen.length })

  const failed = (err: unknown) => {
    if (!open.current) return
    setBusy(null)
    setProblem(
      err instanceof VoteError && err.reason !== 'missing'
        ? err.message
        : "Votes aren't open yet. You can still share this plan.",
    )
  }

  const send = async () => {
    const whatsApp = whatsAppFromTap()
    setBusy('sending')
    setProblem('')
    try {
      const { code, text } = await make()
      // Closed while the link was being made: a change of mind. A window that
      // is open already still gets its message.
      if (!open.current && !whatsApp.ownWindow) return
      sent('whatsapp')
      // The vote first: where WhatsApp takes this page's place, that is what
      // Back returns to.
      if (open.current) onMade(code, 'whatsapp')
      whatsApp.send(text)
    } catch (err) {
      whatsApp.cancel()
      failed(err)
    }
  }

  const copy = async () => {
    const waiting = made !== null
    setBusy('sending')
    setProblem('')
    try {
      const { code, url } = await make()
      if (!open.current) return
      const copied = await copyToClipboard(url)
      if (!open.current) return
      setBusy(null)
      if (!copied) {
        // A browser only lets a page copy right after a tap, and making the
        // link took longer than that. It is here now: one more tap does it.
        if (!waiting) return
        if (window.prompt('Copy this link:', url) === null) {
          setProblem("Didn't copy? Send it on WhatsApp instead.")
          return
        }
      }
      sent('copy')
      onMade(code, copied ? 'copied' : 'by-hand')
    } catch (err) {
      failed(err)
    }
  }

  let hint = 'Pick two or three for them to choose from.'
  if (busy === 'sending') hint = 'Making the link…'
  else if (plans.length === 1 && ofCity === null) hint = 'Looking for others…'
  else if (nothingElse) hint = 'There is nothing to put next to it yet.'
  else if (enough) {
    const until = closingLabel(closingTime(forVote(chosen, now), now), now)
    hint = `Open until ${until}. You can end it sooner.`
  }

  return (
    <VotePanel
      title="Let them choose"
      text="One link for your group. Everyone taps one."
      onClose={onClose}
      foot={
        <>
          {problem ? (
            <p className="sheet-error" role="alert">
              {problem}
            </p>
          ) : (
            <p className="vote-hint">{hint}</p>
          )}
          {nothingElse ? (
            <Link className="sheet-submit vote-find" to={`/?plan=${quest.occasion}`}>
              Find another plan <Arrow />
            </Link>
          ) : (
            <>
              <div className="vote-send">
                <button
                  type="button"
                  className="sheet-submit"
                  onClick={send}
                  disabled={!enough || busy !== null}
                >
                  <ChatIcon />
                  Send on WhatsApp
                </button>
                <button
                  type="button"
                  className="vote-copy"
                  onClick={copy}
                  disabled={!enough || busy !== null}
                >
                  {made ? 'Tap to copy' : 'Copy link'}
                </button>
              </div>
              <p className="qp-share-rules vote-rules">
                By sharing, you agree to our{' '}
                <a href="/terms#sharing-rules" target="_blank" rel="noopener noreferrer">
                  rules for shared quests
                </a>.
              </p>
            </>
          )}
        </>
      }
    >
      <div className="vote-options" role="group" aria-labelledby="vote-panel-title">
        {shown.map((plan) => {
          const on = isIn(plan)
          const card = asSent(plan)
          return (
            <label
              key={plan.id}
              className="vote-option"
              data-on={on}
              data-off={full && !on}
            >
              <input
                type="checkbox"
                className="visually-hidden"
                checked={on}
                disabled={busy !== null || (full && !on)}
                onChange={() => pick(plan)}
              />
              <span className="vote-option-words">
                <span className="vote-option-title">{card.title}</span>
                <span className="vote-facts">
                  <span>{startLabel(card, null, now)}</span> <span>{priceEach(card)}</span>
                </span>
                <span className="vote-option-stops">{stopNames(card).join(', ')}</span>
              </span>
              <Ring on={on} />
            </label>
          )
        })}
        {shown.length < plans.length && (
          <button type="button" className="vote-more" onClick={() => setAll(true)}>
            Show {plans.length - shown.length} more
          </button>
        )}
        {request && !full && (
          <button
            type="button"
            className="vote-option vote-option--new"
            onClick={build}
            disabled={busy !== null}
          >
            <span className="vote-option-words">
              <span className="vote-option-title">
                {busy === 'building' ? 'Building another one…' : 'Build another one'}
              </span>
              <span>Same area, same time, different places.</span>
            </span>
            <span className="vote-plus" data-busy={busy === 'building'} aria-hidden="true" />
          </button>
        )}
      </div>
    </VotePanel>
  )
}
