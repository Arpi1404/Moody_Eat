// How the back control on a quest page should leave: by stepping back in the
// browser's history, or by going to the page it names.

/** Stepping back is right only when this quest was opened from a page of the
 * site in this tab (`direct`) and that page is still the entry just before
 * this one. A shared link, a link from outside or a reload fails the first
 * test; the history index is a second guard for anything uncertain. */
export function backMode({
  direct,
  historyIndex,
}: {
  direct: boolean | undefined
  historyIndex: number | undefined
}): 'history' | 'link' {
  return direct === true && typeof historyIndex === 'number' && historyIndex > 0
    ? 'history'
    : 'link'
}

export type BackTarget = 'home' | 'saved' | 'journal' | 'quests' | 'other'

/** Which page the back control leads to, as a small fixed word for analytics. */
export function backTarget(path: string): BackTarget {
  if (path === '/') return 'home'
  if (path === '/saved') return 'saved'
  if (path === '/journal') return 'journal'
  if (path.startsWith('/by/')) return 'quests'
  return 'other'
}

const isQuestPath = (path: string) =>
  path.startsWith('/quest/') || path.startsWith('/q/')

/** Whether arriving at `next` from `previous` should start at the top of the
 * page. Not when one quest page becomes another, as with one's own version of
 * a shared quest: the page redraws in place and keeps its scroll position. A
 * new plan goes to the top by itself (openPlan in QuestPage). */
export function startsAtTop(previous: string, next: string): boolean {
  return !(isQuestPath(previous) && isQuestPath(next))
}
