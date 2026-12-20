// Back closes an open panel (the planner, Swap, Share, ...) instead of leaving
// the page behind it. On a phone a panel fills the screen, so Back is how most
// people expect to get out of one.
//
// Each open panel has one step of its own in the browser's history, at the
// page's own address. Back takes that step away and the panel closes. Closing
// the panel any other way takes the step away too, so Back never has to be
// pressed twice for one thing.
//
// The router is not told: the page and its address are the same before and
// after, and hearing of a "new" location would make a quest page load again.

type Close = () => void

/** Every open panel's own way of closing, the newest last. */
const panels: Close[] = []

/** A step back of ours is on its way: the browser takes a moment. */
let steppingBack = false
/** The page on screen, by the router's name for its history entry. */
let page = 'default'
/** The address to keep after a step back of ours. A panel can change it:
 * swapping a stop on a shared link gives the plan an address of its own. */
let address = ''

const steps = (): number => window.history.state?.panels ?? 0
const keyOf = (state: { key?: string } | null): string => state?.key ?? 'default'

/** The router shows this page now. */
export function pageShown(key: string): void {
  page = key
}

/** Whether the history now stands on a panel's step. A page opened from inside
 * a panel takes the step's place (`replace`), so Back goes to the page behind
 * the panel and not to the panel. */
export const onPanelStep = (): boolean => steps() > 0

/** Make the history have as many steps as there are open panels. After
 * someone else's Back or Forward the page's own entry has the right address. */
function settle(keepAddress = true): void {
  if (steppingBack) return
  const extra = steps() - panels.length
  if (extra > 0) {
    steppingBack = true
    address = keepAddress ? window.location.href : ''
    window.history.go(-extra)
    return
  }
  for (let missing = -extra; missing > 0; missing--) {
    const state = window.history.state
    window.history.pushState(
      // The router numbers its entries (`idx`), so the step has a number too.
      { ...state, idx: (state?.idx ?? 0) + 1, panels: steps() + 1 },
      '',
    )
  }
}

function onPop(event: PopStateEvent): void {
  const ours = steppingBack
  steppingBack = false
  const aboutPanels = ours || panels.length > 0 || steps() > 0
  if (aboutPanels && keyOf(event.state) === page) {
    event.stopImmediatePropagation()
    if (ours && address && window.location.href !== address) {
      window.history.replaceState(window.history.state, '', address)
    }
  }
  // After a step of ours the panel has closed already, and one that opened in
  // the meantime stays.
  if (!ours) for (const close of panels.slice(steps()).reverse()) close()
  window.setTimeout(() => settle(ours))
}

if (typeof window !== 'undefined') {
  // First in line, so the router hears only what is left for it.
  window.addEventListener('popstate', onPop, true)
  page = keyOf(window.history.state)
  // A reload closes every panel, but the browser keeps their steps.
  if (onPanelStep()) window.setTimeout(() => settle())
}

/** Tell the history that a panel has opened. Returns what to call once it has
 * closed, however that came about. Settled a moment later, so that one panel
 * making way for another keeps the same step. */
export function panelOpened(close: Close): () => void {
  panels.push(close)
  queueMicrotask(() => settle())
  return () => {
    panels.splice(panels.indexOf(close), 1)
    queueMicrotask(() => settle())
  }
}
