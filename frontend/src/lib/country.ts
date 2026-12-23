// Which country a place is in, and what follows from it: the currency its
// prices are shown in, and whether distances are in miles.
//
// Quests are saved in browsers and behind shared links for good, and most
// were made before the server sent a country, so it is also read from what an
// older quest does have: the end of Google's address, or the phone number.

import type { PlaceItem } from '../api'

export type LocatedPlace = Pick<PlaceItem, 'address' | 'phone' | 'country'>

const ADDRESS_ENDINGS: Record<string, string> = {
  india: 'IN',
  usa: 'US',
  'united states': 'US',
  uk: 'GB',
  'united kingdom': 'GB',
}

/** "IN", "US", "GB"…; null when nothing says. An older quest elsewhere comes
 * back as 'other': known to be abroad, not known to be where. */
export function countryOf(place: LocatedPlace): string | 'other' | null {
  if (place.country) return place.country
  const address = typeof place.address === 'string' ? place.address : ''
  const last = address.slice(address.lastIndexOf(',') + 1)
  const named = ADDRESS_ENDINGS[last.trim().replace(/\.$/, '').toLowerCase()]
  if (named) return named
  const phone = typeof place.phone === 'string' ? place.phone.replace(/[^0-9+]/g, '') : ''
  if (phone.startsWith('+91')) return 'IN'
  if (phone.startsWith('+44')) return 'GB'
  // +1 is shared by the US, Canada and others.
  if (phone.startsWith('+')) return 'other'
  return null
}

/** Whether rupee estimates apply. A place that says nothing about itself is
 * one of ours: the curated quests are all in India. */
export function chargesInRupees(place: PlaceItem): boolean {
  if (place.price_range_start_inr != null || place.price_range_end_inr != null) return true
  if (place.price_range_local != null) return false
  const country = countryOf(place)
  return country === null || country === 'IN'
}

// Money written with one sign of its own. Everywhere else the budget marks are
// "$$", as Google Maps and most guides write them.
const SIGNS: Record<string, string> = {
  IN: '₹', GB: '£', JP: '¥', CN: '¥', KR: '₩', TH: '฿', VN: '₫', PH: '₱',
  IL: '₪', NG: '₦', TR: '₺', UA: '₴', BD: '৳',
}
const EURO_COUNTRIES = new Set(
  'AT BE BG CY DE EE ES FI FR GR HR IE IT LT LU LV MT NL PT SI SK'.split(' '),
)

/** The sign budget marks are made of at this place: "₹", "$", "£", "€"… */
export function currencySign(place: PlaceItem | undefined): string {
  if (!place || chargesInRupees(place)) return '₹'
  const country = countryOf(place) ?? ''
  return EURO_COUNTRIES.has(country) ? '€' : (SIGNS[country] ?? '$')
}

const MILE_M = 1609.344

/** "850m", "1.2km"; in the US and the UK "0.5 mi", and feet or yards for what
 * is too short to give in miles. Never negative: see signedDistance. */
export function distanceText(meters: number, place: LocatedPlace): string {
  const country = countryOf(place)
  if (country === 'US' || country === 'GB') {
    const miles = meters / MILE_M
    if (miles >= 0.1) return `${miles.toFixed(1)} mi`
    return country === 'US'
      ? `${Math.round(meters / 0.3048 / 10) * 10} ft`
      : `${Math.round(meters / 0.9144 / 10) * 10} yd`
  }
  return meters >= 1000 ? `${(meters / 1000).toFixed(1)}km` : `${Math.round(meters)}m`
}

/** The same for a difference: "+0.3 mi", "-200m". */
export function signedDistance(meters: number, place: LocatedPlace): string {
  const text = distanceText(Math.abs(meters), place)
  return meters === 0 ? text : `${meters > 0 ? '+' : '-'}${text}`
}
