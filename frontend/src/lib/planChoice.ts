// The plans on offer, between asking for them and picking one.
//
// Kept in sessionStorage so that reloading, or coming back from a plan to
// look at the others, shows the same ones: drawing them again would be another
// set of paid searches, and would not give the same answer.

import type { Quest, QuestGenerationRequest, QuestOption } from '../types/quest'
import { DEFAULT_MOOD } from './moods'

const STORAGE_KEY = 'moodyeat:plan_choice'
/** The most places the server will take to steer clear of. */
const MAX_EXCLUDED = 30

export interface PlanChoiceSet {
  options: QuestOption[]
  /** What they were drawn from. */
  request: QuestGenerationRequest
}

export function keepPlanChoice(choice: PlanChoiceSet): void {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(choice))
  } catch {
    // Storage blocked or full: the page still has them until it is reloaded.
  }
}

export function keptPlanChoice(): PlanChoiceSet | null {
  try {
    const kept = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null') as
      | PlanChoiceSet
      | null
    return kept && Array.isArray(kept.options) && kept.options.length > 0 && kept.request
      ? kept
      : null
  } catch {
    return null
  }
}

/** What a chosen plan was made from, so that Shuffle and Change plan on its
 * page start from that plan and not from the three. */
export function requestForOption(
  request: QuestGenerationRequest,
  option: QuestOption,
): QuestGenerationRequest {
  return {
    ...request,
    mood: option.mood ?? request.mood ?? DEFAULT_MOOD,
    idea: option.idea ?? undefined,
  }
}

const placeIds = (quest: Quest): string[] =>
  quest.stops.map((stop) => stop.place.provider_id).filter(Boolean)

/** The same question again, steering clear of everything just shown. */
export function requestForMore(
  { options, request }: PlanChoiceSet,
  seed: number,
): QuestGenerationRequest {
  const shown = options.flatMap((option) => placeIds(option.quest))
  return {
    ...request,
    variety_seed: seed,
    exclude_place_ids: [
      ...new Set([...shown, ...(request.exclude_place_ids ?? [])]),
    ].slice(0, MAX_EXCLUDED),
  }
}
