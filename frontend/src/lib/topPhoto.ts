// The photo at the top of the home page goes first. Asked for together with
// the pictures further down, on a slow connection they all arrive late
// together. So the others wait until it is there, until the visitor scrolls or
// touches the cards, or this long at most. Once per visit.

const WAIT_MS = 2500

let done = false
const waiting = new Set<() => void>()

export function isTopPhotoDone(): boolean {
  return done
}

/** The photo has come, or will not: the other pictures may load. */
export function topPhotoDone(): void {
  if (done) return
  done = true
  waiting.forEach((tell) => tell())
}

/** Tells when the others may load. The wait starts with the first to ask. */
export function onTopPhotoDone(tell: () => void): () => void {
  if (waiting.size === 0 && !done) {
    window.setTimeout(topPhotoDone, WAIT_MS)
    window.addEventListener('scroll', topPhotoDone, { once: true, passive: true })
  }
  waiting.add(tell)
  return () => {
    waiting.delete(tell)
  }
}

/** For the tests: a new visit. */
export function resetTopPhoto(): void {
  done = false
  waiting.clear()
}
