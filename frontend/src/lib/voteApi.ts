// The server's side of a group vote. See backend/vote_routes.py.

import { getApiBase } from '../api'
import type { Quest } from '../types/quest'
import type { Vote, VoteState } from './vote'

export type VoteFailure =
  /** No such vote, or it is over a month old. */
  | 'missing'
  | 'closed'
  /** Turned down, with the reason in plain words. */
  | 'refused'
  /** Too many taps, offline, or a server having a bad moment. */
  | 'unreachable'

const TRY_AGAIN = "That didn't go through. Tap again."
const TOO_FAST = 'That was a lot of taps. Wait a minute, then try again.'

export class VoteError extends Error {
  readonly reason: VoteFailure

  constructor(reason: VoteFailure, message = TRY_AGAIN) {
    super(message)
    this.reason = reason
  }
}

async function ask<T>(path: string, secret: string | null, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  if (secret) headers.Authorization = `Bearer ${secret}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  let answer: unknown
  try {
    res = await fetch(`${getApiBase()}/api/vote${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    // Read here too: a connection can be lost halfway through an answer.
    answer = await res.json()
  } catch {
    throw new VoteError('unreachable')
  }
  if (res.ok) return answer as T
  if (res.status === 429) throw new VoteError('unreachable', TOO_FAST)
  const { detail } = answer as { detail?: { code?: string; message?: string } }
  const { code, message } = detail ?? {}
  if (code === 'vote_closed') throw new VoteError('closed', message)
  if (res.status >= 500) throw new VoteError('unreachable', message)
  // A code this page made up has no reason: a server without votes, or a link
  // that is no vote's.
  if (!code || code === 'vote_not_found') throw new VoteError('missing')
  throw new VoteError('refused', message)
}

/** Put plans to a vote. Gives back its code, for the link /v/<code>. */
export async function startVote(quests: Quest[], closesAt: Date, secret: string): Promise<string> {
  const body = { quests, closes_at: closesAt.toISOString() }
  return (await ask<{ code: string }>('', secret, body)).code
}

export const fetchVote = (code: string, secret: string | null): Promise<Vote> =>
  ask(`/${encodeURIComponent(code)}`, secret)

/** The same without the plans, which never change. */
export const refreshVote = (code: string, secret: string | null): Promise<VoteState> =>
  ask(`/${encodeURIComponent(code)}?plans=0`, secret)

/** Vote, or move the vote. `name` is left as it is when not given. */
export const castVote = (
  code: string,
  secret: string,
  choice: number,
  name?: string,
): Promise<VoteState> => ask(`/${encodeURIComponent(code)}/ballot`, secret, { choice, name })

export const endVote = (code: string, secret: string, choice: number): Promise<VoteState> =>
  ask(`/${encodeURIComponent(code)}/close`, secret, { choice })
