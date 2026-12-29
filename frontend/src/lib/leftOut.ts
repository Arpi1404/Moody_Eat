// A quest's total adds up only the stops that have a price. This says, in a word
// or two, what the rest is: "+ museum ticket". Never an amount.

import type { Quest, Stop } from '../types/quest'
import { questPriceLabel, stopPriceLabel } from './budget'

// What Google calls a place that charges to get in or to play.
const CHARGES = new Map<string, string>([
  ['movie_theater', 'film ticket'],
  ['museum', 'museum ticket'],
  ['art_museum', 'museum ticket'],
  ['history_museum', 'museum ticket'],
  ['zoo', 'zoo ticket'],
  ['wildlife_park', 'zoo ticket'],
  ['aquarium', 'aquarium ticket'],
  ['planetarium', 'show ticket'],
  ['comedy_club', 'show ticket'],
  ['performing_arts_theater', 'show ticket'],
  ['amusement_park', 'ride tickets'],
  ['water_park', 'ride tickets'],
  ['roller_coaster', 'ride tickets'],
  ['ferris_wheel', 'ride tickets'],
  ['bowling_alley', 'bowling'],
  ['amusement_center', 'games'],
  ['video_arcade', 'games'],
  ['indoor_playground', 'play area'],
  ['go_karting_venue', 'karting'],
  ['ice_skating_rink', 'skating'],
  ['miniature_golf_course', 'mini golf'],
  ['paintball_center', 'paintball'],
  ['karaoke', 'karaoke'],
  ['art_studio', 'studio fee'],
  ['sports_complex', 'court hire'],
  ['sports_club', 'court hire'],
  ['sports_activity_location', 'court hire'],
  ['athletic_field', 'court hire'],
  ['tennis_court', 'court hire'],
])

// Nothing to pay to be there.
const FREE = new Set([
  'beach',
  'park',
  'city_park',
  'state_park',
  'national_park',
  'garden',
  'dog_park',
  'playground',
  'hiking_area',
  'plaza',
  'library',
  'book_store',
  'store',
  'market',
  'shopping_mall',
  'place_of_worship',
  'hindu_temple',
  'mosque',
  'church',
  'synagogue',
  'buddhist_temple',
  'shinto_shrine',
  'lake',
  'river',
  'woods',
  'scenic_spot',
  'marina',
  'bridge',
  'fountain',
  'picnic_ground',
])

const DESSERT = new Set([
  'bakery',
  'dessert_shop',
  'dessert_restaurant',
  'ice_cream_shop',
  'pastry_shop',
  'confectionery',
  'cake_shop',
  'donut_shop',
  'chocolate_shop',
  'candy_store',
  'acai_shop',
  // A dessert stop can be a treat picked up in a mall.
  'shopping_mall',
])

// Card moves made over the sweet stop, which can be at a plain cafe.
const OVER_DESSERT = new Set(['two_spoons', 'loser_pays', 'worst_order_pays', 'two_truths'])

/** The word for one stop that has no price, or null when being there is free. */
function costName({ place, category, move }: Stop): string | null {
  const primary = place.primary_type ?? ''
  const types = Array.isArray(place.types) ? place.types : []
  // A card can have you spend where just being there is free, so what it asks
  // for goes first: a book each, or a game at a mall's arcade or a snooker club.
  if (move === 'pick_a_book') return 'a book'
  if (move === 'play_for_it') {
    if (primary === 'bowling_alley' || types.includes('bowling_alley')) return 'bowling'
    const game = CHARGES.get(primary)
    return game && game !== 'court hire' ? game : 'games'
  }
  if (category === 'restaurant') return 'meal'
  if (category === 'bar') return 'drinks'
  if (category === 'cafe') {
    if (primary === 'juice_shop') return 'drinks'
    return DESSERT.has(primary) || OVER_DESSERT.has(move ?? '') ? 'dessert' : 'coffee'
  }
  // What a place mainly is goes before the rest of its tags: a park with a
  // boating tag is a park, a "tourist attraction" tagged museum charges.
  const fee = CHARGES.get(primary)
  if (fee) return fee
  if (FREE.has(primary)) return null
  // Many galleries are free, including ones Google also tags as a museum.
  if (primary === 'art_gallery') return 'any entry fee'
  const tagged = types.map((type) => CHARGES.get(type)).find(Boolean)
  if (tagged) return tagged
  if (types.some((type) => FREE.has(type))) return null
  // Galleries, sights and monuments: some charge to get in and some do not.
  return category === 'activity' ? 'activity' : 'any entry fee'
}

// The ones short enough to stand in a pair: "+ ticket & dessert".
const PAIRED = new Map<string, string>([
  ['a book', 'book'],
  ['museum ticket', 'ticket'],
  ['film ticket', 'film'],
  ['bowling', 'bowling'],
  ['games', 'games'],
  ['meal', 'meal'],
  ['dessert', 'dessert'],
  ['coffee', 'coffee'],
  ['drinks', 'drinks'],
])

/** "+ museum ticket" to follow a total that leaves a stop out. Null when
 * nothing is left out, and when there is no total (questPriceLabel). */
export function leftOutText(quest: Quest): string | null {
  if (!questPriceLabel(quest)) return null
  const unpriced = quest.stops.filter((stop) => stopPriceLabel(stop) === null)
  // A total always comes from priced stops. With none, there is no telling
  // what it covers, so nothing is claimed.
  if (unpriced.length === quest.stops.length) return null
  const names = new Set<string>()
  for (const stop of unpriced) {
    const name = costName(stop)
    if (name) names.add(name)
  }
  if (names.size === 0) return null
  const [first] = names
  if (names.size === 1) return `+ ${first}`
  if ([...names].every((name) => / tickets?$/.test(name))) return '+ tickets'
  const pair = [...names].map((name) => PAIRED.get(name))
  return pair.length === 2 && pair[0] && pair[1]
    ? `+ ${pair[0]} & ${pair[1]}`
    : '+ other costs'
}
