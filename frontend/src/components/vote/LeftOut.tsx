import { leftOutText } from '../../lib/leftOut'
import type { Quest } from '../../types/quest'

/** What a plan's price leaves out, after it in a vote's line of facts. */
export function LeftOut({ quest }: { quest: Quest }) {
  const words = leftOutText(quest)
  return words && <span className="vote-extra">{words}</span>
}
