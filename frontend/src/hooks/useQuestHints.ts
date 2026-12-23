import { useCallback, useEffect, useRef, useState } from 'react'
import { track } from '../lib/analytics'
import {
  QUEST_HINTS,
  clearHintSeen,
  hintSeen,
  markHintSeen,
  type QuestHint,
} from '../lib/onboarding'

/** A beat of quiet after one hint leaves, so the next reads as a new thing. */
const REST_MS = 900

/** The part of the screen a control must be in before its hint shows: clear of
 * the bars at the top and bottom, with room for the bubble on its side. The
 * controls carry a matching data-hint. Share is not here: it sits in the
 * bottom bar, which is always in view. */
const IN_VIEW: Partial<Record<QuestHint, string>> = {
  checkoff: '-56px 0px -150px 0px',
  swap: '-56px 0px -150px 0px',
  reorder: '-56px 0px -150px 0px',
  changeplan: '-56px 0px -190px 0px',
  shuffle: '-56px 0px -190px 0px',
  addremove: '-150px 0px -92px 0px',
}

/** The whole control, not its first pixel. A hair under 1, as a browser's own
 * rounding can stop short of it. */
const WHOLE = 0.99

const canWatch = typeof IntersectionObserver !== 'undefined'

/** Which one-time hint the quest page should show right now, if any.
 *
 * `eligible` says which hints make sense at this moment: the control is on
 * screen and can be used. Only one hint shows at a time, and each is gone for
 * good once it is dismissed or the person uses the control it points at.
 * `paused` holds every hint back while a sheet or toast has the screen.
 * `order` decides which goes first when several could show.
 * `waitForView` keeps a hint back until its control has been scrolled into
 * view, so it never shows half under a bar or somewhere they cannot see. */
export function useQuestHints(
  eligible: Partial<Record<QuestHint, boolean>>,
  paused: boolean,
  order: readonly QuestHint[] = QUEST_HINTS,
  waitForView = true,
) {
  const [seen, setSeen] = useState<ReadonlySet<QuestHint>>(
    () => new Set(QUEST_HINTS.filter(hintSeen)),
  )
  const [resting, setResting] = useState(false)
  // The hint whose control came into view. It then stays, so that scrolling on
  // does not make it come and go.
  const [found, setFound] = useState<QuestHint | null>(null)
  const restTimer = useRef<number | null>(null)
  const reported = useRef(new Set<QuestHint>())

  // The hints that could show now, first choice first.
  const could =
    paused || resting
      ? []
      : order.filter((hint) => eligible[hint] && !seen.has(hint))
  const anywhere = (hint: QuestHint) =>
    !waitForView || !canWatch || IN_VIEW[hint] === undefined

  const hint =
    could.find((each) => each === found) ?? could.find(anywhere) ?? null

  // Every one of them is watched, not just the first: a control at the end of
  // the page must not hold back the hint of one that is on the screen.
  const watched = hint ? '' : could.join(' ')
  useEffect(() => {
    if (!watched) return
    const names = watched.split(' ') as QuestHint[]
    const watchers = names.flatMap((name) => {
      const control = document.querySelector(`[data-hint="${name}"]`)
      if (!control) return []
      const watcher = new IntersectionObserver(
        (entries) => {
          if (!entries.some((entry) => entry.intersectionRatio >= WHOLE)) return
          // Several can come into view at once, reported in any order: the
          // first choice wins.
          setFound((now) =>
            now && names.includes(now) && names.indexOf(now) < names.indexOf(name)
              ? now
              : name,
          )
        },
        { rootMargin: IN_VIEW[name], threshold: WHOLE },
      )
      watcher.observe(control)
      return [watcher]
    })
    return () => watchers.forEach((watcher) => watcher.disconnect())
  }, [watched])

  // Read by the callbacks below, so they can stay stable between renders.
  const showing = useRef<QuestHint | null>(null)
  useEffect(() => {
    showing.current = hint
  }, [hint])

  useEffect(() => {
    if (!hint || reported.current.has(hint)) return
    reported.current.add(hint)
    track('hint_shown', { hint })
  }, [hint])

  useEffect(
    () => () => {
      if (restTimer.current) window.clearTimeout(restTimer.current)
    },
    [],
  )

  const retire = useCallback((target: QuestHint) => {
    markHintSeen(target)
    setSeen((current) =>
      current.has(target) ? current : new Set(current).add(target),
    )
    if (showing.current !== target) return
    setResting(true)
    if (restTimer.current) window.clearTimeout(restTimer.current)
    restTimer.current = window.setTimeout(() => setResting(false), REST_MS)
  }, [])

  /** "Got it" on the hint itself. */
  const dismissHint = useCallback(
    (target: QuestHint) => {
      track('hint_dismissed', { hint: target })
      retire(target)
    },
    [retire],
  )

  /** The person used the control, with or without its hint on screen. Either
   * way they know it now, so the hint never needs to show. */
  const hintUsed = useCallback(
    (target: QuestHint) => {
      if (showing.current === target) track('hint_followed', { hint: target })
      retire(target)
    },
    [retire],
  )

  /** Forget every hint, so each is offered again. Works for this visit even
   * where the browser gives us nowhere to remember things. */
  const replayHints = useCallback(() => {
    QUEST_HINTS.forEach(clearHintSeen)
    reported.current.clear()
    if (restTimer.current) window.clearTimeout(restTimer.current)
    setResting(false)
    setFound(null)
    setSeen(new Set())
    track('hints_replayed')
  }, [])

  return { hint, dismissHint, hintUsed, replayHints }
}
