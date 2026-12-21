// What was wrong with a stop: the first thing Swap asks. The keys are the
// SwapReason values in backend/models.py: change one, change both (a backend
// test compares them).

import type { StopCategory, SwapReason } from '../types/quest'

export interface SwapReasonOption {
  key: SwapReason
  /** On the chip. */
  label: string
  /** Completes "… found near here." when a search comes back empty. */
  nothing: string
}

const REASONS: readonly SwapReasonOption[] = [
  { key: 'quieter', label: 'Quieter', nothing: 'Nothing quieter' },
  { key: 'livelier', label: 'More fun', nothing: 'Nothing livelier' },
  { key: 'fancier', label: 'Fancier', nothing: 'Nothing fancier' },
  { key: 'different', label: 'Something different', nothing: 'Nothing different' },
]

const SERVES_SOMETHING: readonly StopCategory[] = ['restaurant', 'cafe', 'bar']

/** The reasons that make sense for a stop: there is no fancier park. */
export function swapReasonsFor(category: StopCategory): readonly SwapReasonOption[] {
  return SERVES_SOMETHING.includes(category)
    ? REASONS
    : REASONS.filter((reason) => reason.key !== 'fancier')
}

export function swapReason(key: string | null): SwapReasonOption | undefined {
  return REASONS.find((reason) => reason.key === key)
}
