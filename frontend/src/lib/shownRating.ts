import type { Quest, Stop } from '../types/quest'

/** The rating to show for a stop, or null. Google's rating may not be kept, so
 * a ready-made plan carries none. A copy of one saved or shared before 24 Dec
 * 2026 still has the old number: those stops are the ones with no distance,
 * which a place found by searching always has. */
export function shownRating(quest: Quest, stop: Stop): number | null {
  if (quest.origin === 'curated' && stop.place.distance_meters === 0) return null
  return stop.place.rating ?? null
}
