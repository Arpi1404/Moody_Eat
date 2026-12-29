// A group vote (/v/<code>): two or three plans as cards. One tap chooses, the
// counts show after it, and the winner takes the page once it is over.

import { type CSSProperties, type FormEvent, type ReactNode, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { QuestPhoto } from '../components/CatalogueQuest'
import { EndVoteSheet } from '../components/vote/EndVoteSheet'
import { LeftOut } from '../components/vote/LeftOut'
import { Arrow, Faces, Ring, Tally } from '../components/vote/VoteParts'
import { useVote } from '../hooks/useVote'
import { track } from '../lib/analytics'
import { lengthText, shortStopName, stopNames } from '../lib/catalogue'
import { cutText } from '../lib/gift'
import { leftOutText } from '../lib/leftOut'
import {
  type Vote,
  type VotePlan,
  VOTER_NAME_MAX,
  closingLabel,
  faces,
  inviteMessage,
  planLink,
  priceEach,
  resultMessage,
  startLabel,
  stopTime,
  voteAnswer,
  voteQuestion,
  votesText,
  whyThisOne,
} from '../lib/vote'
import { keepName, lastName } from '../lib/voteStore'
import { whatsAppFromTap } from '../lib/whatsapp'
import type { Quest } from '../types/quest'
import '../vote.css'

/** Each link is its own vote: nothing carries over from one to the next. */
export function VotePage() {
  const { code = '' } = useParams<{ code: string }>()
  return <OneVote key={code} code={code} />
}

function OneVote({ code }: { code: string }) {
  const { vote, failed, problem, cast, end, retry } = useVote(code)
  const [ending, setEnding] = useState(false)
  const now = new Date()

  if (failed === 'unreachable') {
    return (
      <NoVote title="We can't reach the vote right now." onRetry={retry}>
        Check your connection, or wait a minute, then try again.
      </NoVote>
    )
  }
  if (failed) {
    return (
      <NoVote title="This vote isn't here.">
        The link was cut short, or the vote ended over a month ago. Ask whoever sent it to
        send it again.
      </NoVote>
    )
  }
  if (!vote) return <Waiting />
  if (vote.closed ? vote.winner === null : vote.plans.every((plan) => !plan.quest)) {
    return <NoVote title="This vote isn't here.">Its plans were taken down.</NoVote>
  }
  if (vote.closed) return <Winner vote={vote} now={now} />

  const pick = (index: number) => {
    if (vote.mine === index) return
    track('vote_cast', { plan: index + 1, moved: vote.mine !== null })
    void cast(index)
  }

  return (
    <Page count={vote.votes > 0 ? `${votesText(vote.votes)} in` : 'No votes yet'}>
      <h1 className="vote-title">{voteQuestion(vote.day, now)}</h1>
      <Under vote={vote} now={now} problem={problem} cast={cast} />
      <ul className="vote-list" style={{ '--plans': vote.plans.length } as CSSProperties}>
        {vote.plans.map((plan, index) => (
          <PlanCard
            key={plan.id}
            vote={vote}
            plan={plan}
            index={index}
            now={now}
            onPick={() => pick(index)}
          />
        ))}
      </ul>
      <footer className="vote-end">
        {vote.maker ? (
          <>
            <button type="button" className="vote-link" onClick={() => setEnding(true)}>
              End the vote
            </button>
            <button
              type="button"
              className="vote-link"
              onClick={() => {
                track('vote_sent', { again: true, method: 'whatsapp' })
                const url = `${window.location.origin}/v/${vote.code}`
                const text = inviteMessage(vote.day, new Date(vote.closes_at), url, new Date())
                whatsAppFromTap().send(text)
              }}
            >
              Send it again
            </button>
          </>
        ) : (
          // Not before their tap: until then there is one thing to do here.
          vote.mine !== null && <BuildYourOwn />
        )}
        <Credit />
      </footer>
      {ending && (
        <EndVoteSheet vote={vote} onEnd={end} onClose={() => setEnding(false)} />
      )}
    </Page>
  )
}

function Page({ count, children }: { count?: string; children: ReactNode }) {
  return (
    <main className="vote">
      <header className="vote-top">
        <Link to="/" className="vote-logo" aria-label="MoodyEat home">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <rect width="32" height="32" rx="10" fill="var(--accent)" />
            <g transform="translate(7 7)" fill="#fff">
              <path
                d="M9 2C9 2 4 5 4 10C4 12.76 6.24 15 9 15C11.76 15 14 12.76 14 10C14 5 9 2 9 2Z"
                opacity="0.92"
              />
              <circle cx="9" cy="10" r="2.5" />
            </g>
          </svg>
          <span>
            Moody<span>Eat</span>
          </span>
        </Link>
        {count && <span role="status">{count}</span>}
      </header>
      {children}
    </main>
  )
}

/** The line under the question: how it works, then when it closes and the
 * name. A name is asked for only once there is a vote to put it to. */
function Under({
  vote,
  now,
  problem,
  cast,
}: {
  vote: Vote
  now: Date
  problem: string
  cast: (choice: number, name?: string) => Promise<boolean>
}) {
  const sent = (useLocation().state as { sent?: string } | null)?.sent
  const [naming, setNaming] = useState(false)
  const [typed, setTyped] = useState('')
  const closes = closingLabel(new Date(vote.closes_at), now)

  if (naming && vote.mine !== null) {
    const save = async (event: FormEvent) => {
      event.preventDefault()
      const name = typed.trim()
      if (name === vote.my_name) return setNaming(false)
      if (await cast(vote.mine!, name)) {
        keepName(name)
        track('vote_named', { named: Boolean(name) })
        setNaming(false)
      }
    }
    return (
      <form className="vote-name" onSubmit={save}>
        <input
          autoFocus
          value={typed}
          placeholder="Your name"
          aria-label="Your name. Everyone in this vote can see it."
          autoComplete="given-name"
          autoCapitalize="words"
          enterKeyHint="done"
          onChange={(event) => setTyped(cutText(event.target.value, VOTER_NAME_MAX))}
          onKeyDown={(event) => {
            if (event.key === 'Escape') setNaming(false)
          }}
        />
        <button type="submit" className="vote-link">
          Save
        </button>
        {problem && (
          <p className="vote-problem" role="alert">
            {problem}
          </p>
        )}
      </form>
    )
  }

  if (problem) {
    return (
      <p className="vote-under vote-problem" role="alert">
        {problem}
      </p>
    )
  }
  if (vote.mine === null) {
    return (
      <p className="vote-under">
        {sent === 'copied' && vote.votes === 0
          ? 'Link copied. Paste it in your group, then tap yours.'
          : `Tap one. You can switch until ${closes}.`}
      </p>
    )
  }
  return (
    <p className="vote-under">
      Closes at {closes}.{' '}
      <button
        type="button"
        className="vote-link vote-link--inline"
        onClick={() => {
          setTyped(vote.my_name || lastName())
          setNaming(true)
        }}
      >
        {vote.my_name ? `You're ${vote.my_name}` : 'Add your name'}
      </button>
    </p>
  )
}

function PlanCard({
  vote,
  plan: { id, quest },
  index,
  now,
  onPick,
}: {
  vote: Vote
  plan: VotePlan
  index: number
  now: Date
  onPick: () => void
}) {
  if (!quest) {
    return <li className="vote-card vote-card--gone">This plan was taken down.</li>
  }
  const mine = vote.mine === index
  const result = vote.results?.[index]
  return (
    <li className="vote-card" data-mine={mine}>
      <div className="vote-photo">
        <QuestPhoto quest={quest} />
        <Ring on={mine} />
      </div>
      <div className="vote-body">
        <h2 className="vote-name-of">{quest.title}</h2>
        <p className="vote-facts">
          <span>{startLabel(quest, vote.day, now)}</span> <span>{priceEach(quest)}</span>
          <LeftOut quest={quest} />
        </p>
        <ol className="vote-stops">
          {stopNames(quest).map((name, stop) => (
            <li key={stop}>
              <b aria-hidden="true">{stop + 1}</b>
              <span>{name}</span>
            </li>
          ))}
        </ol>
        {/* It covers the card. "See plan" lies over it. */}
        <button
          type="button"
          className="vote-pick"
          aria-pressed={mine}
          aria-label={`Vote for ${quest.title}`}
          onClick={onPick}
        />
        <div className="vote-foot">
          {result && vote.votes > 0 && (
            <>
              <i
                className="vote-share"
                aria-hidden="true"
                style={{ transform: `scaleX(${result.votes / vote.votes})` }}
              />
              <Tally result={result} mine={mine} />
            </>
          )}
          <Link
            {...planLink(vote.code, id)}
            className="vote-see"
            aria-label={`See the plan: ${quest.title}`}
            onClick={() => track('vote_plan_opened', { from: 'card' })}
          >
            See plan <Arrow />
          </Link>
        </div>
      </div>
    </li>
  )
}

function Winner({ vote, now }: { vote: Vote; now: Date }) {
  const index = vote.winner!
  const { id, quest } = vote.plans[index] as { id: string; quest: Quest }
  const result = vote.results![index]
  const why = whyThisOne(vote)
  return (
    <Page count={votesText(vote.votes)}>
      <h1 className="vote-title">{voteAnswer(vote.day, now)}</h1>
      <p className="vote-who">
        {why.byVotes && <Faces who={faces(result, vote.mine === index, 5)} />}
        <span>{why.text}</span>
      </p>
      <article className="vote-won">
        <div className="vote-won-photo">
          <QuestPhoto quest={quest} />
        </div>
        <div className="vote-won-body">
          <h2>{quest.title}</h2>
          <p>
            {!vote.day && quest.outing_date ? `${startLabel(quest, null, now)} · ` : ''}
            {lengthText(quest)} · {priceEach(quest)} {leftOutText(quest)}
          </p>
          <ol className="vote-stops">
            {quest.stops.map((stop, order) => (
              <li key={order}>
                <b aria-hidden="true">{order + 1}</b>
                <span>{shortStopName(stop.place.name)}</span>
                <em>{stopTime(stop)}</em>
              </li>
            ))}
          </ol>
          <Link
            {...planLink(vote.code, id)}
            className="vote-go"
            onClick={() => track('vote_plan_opened', { from: 'winner' })}
          >
            See the plan <Arrow />
          </Link>
        </div>
      </article>
      {vote.plans.map(
        (other, place) =>
          other.quest &&
          place !== index && (
            <Link
              key={other.id}
              {...planLink(vote.code, other.id)}
              className="vote-other"
              onClick={() => track('vote_plan_opened', { from: 'other' })}
            >
              <i>
                <QuestPhoto quest={other.quest} />
              </i>
              <span>{other.quest.title}</span>
              {votesText(vote.results![place].votes)}
            </Link>
          ),
      )}
      <footer className="vote-end">
        {vote.maker ? (
          <button
            type="button"
            className="vote-link"
            onClick={() => {
              track('vote_result_sent')
              const url = `${window.location.origin}/q/${id}`
              whatsAppFromTap().send(resultMessage(vote, url, new Date()))
            }}
          >
            Tell the group <Arrow />
          </button>
        ) : (
          <BuildYourOwn />
        )}
        <Credit />
      </footer>
    </Page>
  )
}

function BuildYourOwn() {
  return (
    <Link
      to="/?plan=friends"
      className="vote-link"
      onClick={() => track('vote_build_own_tapped')}
    >
      Build a quest of your own <Arrow />
    </Link>
  )
}

/** Google's rules for showing what its map knows about a place. */
function Credit() {
  return (
    <span className="vote-credit" translate="no">
      Google Maps
    </span>
  )
}

function Waiting() {
  return (
    <Page>
      <h1 className="vote-title">Which one?</h1>
      <p className="vote-under" role="status">
        Getting the plans…
      </p>
      <ul className="vote-list" aria-hidden="true">
        {[0, 1, 2].map((index) => (
          <li key={index} className="vote-card vote-card--waiting">
            <div className="vote-photo" />
          </li>
        ))}
      </ul>
    </Page>
  )
}

function NoVote({
  title,
  children,
  onRetry,
}: {
  title: string
  children: ReactNode
  onRetry?: () => void
}) {
  return (
    <Page>
      <div className="vote-empty">
        <h1 className="vote-title">{title}</h1>
        <p className="vote-under">{children}</p>
        {onRetry ? (
          <button type="button" className="vote-go" onClick={onRetry}>
            Try again
          </button>
        ) : (
          <Link to="/?plan=friends" className="vote-go">
            Build a quest of your own <Arrow />
          </Link>
        )}
      </div>
    </Page>
  )
}
