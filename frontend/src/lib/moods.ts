// What the outing should feel like: the planner's one question about taste.
// The keys are the Mood values in backend/models.py: change one, change both
// (a backend test compares them).

import type { Mood } from '../types/quest'
import type { OccasionKey } from './occasions'

export const DEFAULT_MOOD: Mood = 'surprise'

/** In the order the planner lists them. */
export const MOODS: readonly Mood[] = ['talk', 'fun', 'food', 'outside', 'surprise']

const LABELS: Record<Mood, string> = {
  talk: 'Just talk',
  fun: 'Do something fun',
  food: 'Eat really well',
  outside: 'Get outside',
  surprise: 'Surprise me',
}

// Nobody goes out alone to talk, and a family is not after a long chat.
const TALK_LABELS: Partial<Record<OccasionKey, string>> = {
  solo: 'Slow down',
  family: 'Take it easy',
}

export function moodLabel(mood: Mood, occasion: OccasionKey): string {
  return (mood === 'talk' && TALK_LABELS[occasion]) || LABELS[mood]
}
