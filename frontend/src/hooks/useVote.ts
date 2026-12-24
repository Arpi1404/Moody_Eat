// One vote on screen: fetches it, keeps its counts fresh while somebody is
// looking, and sends what this browser chooses.

import { useCallback, useEffect, useRef, useState } from 'react'
import { track } from '../lib/analytics'
import { type Vote, type VoteState, withMyVote } from '../lib/vote'
import { VoteError, castVote, endVote, fetchVote, refreshVote } from '../lib/voteApi'
import { keepSecret, newSecret, secretFor } from '../lib/voteStore'

const EVERY_MS = 20_000
/** A page left open stops asking after a quarter of an hour. */
const MOST_ASKS = 45

/** Votes this tab has shown: Back from a plan finds the vote as it was. */
const seen = new Map<string, Vote>()

const isMissing = (err: unknown) => err instanceof VoteError && err.reason === 'missing'

export function useVote(code: string) {
  const [vote, setVote] = useState<Vote | null>(() => seen.get(code) ?? null)
  const [failed, setFailed] = useState<'missing' | 'unreachable' | null>(null)
  /** Tapped, and not with the server yet. */
  const [wanted, setWanted] = useState<number | null>(null)
  /** Why the last tap did not count, in words to show. */
  const [problem, setProblem] = useState('')
  const [tries, setTries] = useState(0)
  const taps = useRef(0)
  /** Goes up when this browser sends something and when it hears back. An
   * answer to a question asked before that is out of date. */
  const turn = useRef(0)
  const queue = useRef<Promise<boolean>>(Promise.resolve(true))

  const update = useCallback(
    (news: Vote | VoteState) => {
      const next = { ...seen.get(code), ...news } as Vote
      seen.set(code, next)
      setVote(next)
    },
    [code],
  )

  const refresh = useCallback(() => {
    const asked = turn.current
    refreshVote(code, secretFor(code)).then(
      (news) => {
        if (asked === turn.current) update(news)
      },
      // Not reached: the counts stay as they are, and it asks again soon.
      (err: unknown) => {
        if (isMissing(err)) setFailed('missing')
      },
    )
  }, [code, update])

  useEffect(() => {
    if (seen.has(code)) {
      refresh()
      return
    }
    let left = false
    fetchVote(code, secretFor(code)).then(
      (news) => {
        if (left) return
        update(news)
        track('vote_opened', {
          closed: news.closed,
          votes: news.votes,
          maker: news.maker,
          voted: news.mine !== null,
        })
      },
      (err: unknown) => {
        if (!left) setFailed(isMissing(err) ? 'missing' : 'unreachable')
      },
    )
    return () => {
      left = true
    }
  }, [code, tries, refresh, update])

  const closesAt = vote?.closes_at
  const open = vote !== null && !vote.closed
  useEffect(() => {
    if (!open || !closesAt) return
    let asks = 0
    const every = window.setInterval(() => {
      if (document.visibilityState !== 'visible' || asks >= MOST_ASKS) return
      asks += 1
      refresh()
    }, EVERY_MS)
    const onReturn = () => {
      if (document.visibilityState !== 'visible') return
      asks = 0
      refresh()
    }
    // It closes while they look at it.
    const over = window.setTimeout(refresh, Date.parse(closesAt) - Date.now() + 1000)
    document.addEventListener('visibilitychange', onReturn)
    return () => {
      window.clearInterval(every)
      window.clearTimeout(over)
      document.removeEventListener('visibilitychange', onReturn)
    }
  }, [open, closesAt, refresh])

  /** Sends what this browser chose. The answer is the newest there is. */
  const send = useCallback(
    async (ask: Promise<VoteState>) => {
      turn.current += 1
      try {
        const news = await ask
        turn.current += 1
        update(news)
      } catch (err) {
        turn.current += 1
        // Over since they last looked: the winner is what they want to see.
        if (err instanceof VoteError && err.reason === 'closed') refresh()
        throw err
      }
    },
    [refresh, update],
  )

  /** Vote, or move the vote, or put a name to it. True once it counts. */
  const cast = useCallback(
    (choice: number, name?: string): Promise<boolean> => {
      const tap = ++taps.current
      setProblem('')
      setWanted(choice)
      // One at a time: two on their way at once could arrive the wrong way round.
      queue.current = queue.current.then(async () => {
        if (tap !== taps.current) return false
        // Kept before it is sent. An answer that gets lost must not turn the
        // next try into a second voter.
        const secret = secretFor(code) ?? newSecret()
        keepSecret(code, secret)
        try {
          await send(castVote(code, secret, choice, name))
          return true
        } catch (err) {
          if (tap === taps.current) setProblem((err as Error).message)
          return false
        } finally {
          if (tap === taps.current) setWanted(null)
        }
      })
      return queue.current
    },
    [code, send],
  )

  /** Go with one plan and end the vote. Throws a VoteError when it cannot. */
  const end = useCallback(
    (choice: number) => send(endVote(code, secretFor(code) ?? '', choice)),
    [code, send],
  )

  return {
    vote: vote && wanted !== null ? withMyVote(vote, wanted) : vote,
    failed,
    problem,
    cast,
    end,
    refresh,
    retry: () => {
      setFailed(null)
      setTries((n) => n + 1)
    },
  }
}
