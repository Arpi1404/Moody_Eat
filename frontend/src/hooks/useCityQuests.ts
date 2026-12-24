// The ready-made plans of a city, for a page other than home. They come from
// our own server and cost no search.

import { useEffect, useState } from 'react'
import { fetchCuratedQuests } from '../api'
import type { CityKey } from '../lib/cities'
import { cacheCityQuests, cachedCityQuests } from '../lib/homeReturn'
import type { Quest } from '../types/quest'

/** At once when the home page has had them, else null until they are here.
 * None without a city, or when they cannot be reached. */
export function useCityQuests(city: CityKey | null): Quest[] | null {
  const [quests, setQuests] = useState(() => (city ? (cachedCityQuests(city) ?? null) : []))

  useEffect(() => {
    if (!city || quests) return
    let left = false
    fetchCuratedQuests(city).then(
      (found) => {
        cacheCityQuests(city, found)
        if (!left) setQuests(found)
      },
      () => {
        if (!left) setQuests([])
      },
    )
    return () => {
      left = true
    }
  }, [city, quests])

  return quests
}
