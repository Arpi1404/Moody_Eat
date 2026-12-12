// "Book a table or check offers" on a food or drink stop: Zomato, Swiggy
// Dineout and EazyDiner.
//
// We know a place by its Google id, and none of the three has a public
// address that opens a place by name. Checked December 2026: Zomato and
// EazyDiner ignore search text in the address and list the whole city, and
// Swiggy's search page is for delivery. So each link is a web search kept to
// that one site. Where the site lists the place, its page is the first
// result (and opens the site's app on a phone that has it); where it does
// not, that is plain to see, which a guessed address would hide.
//
// The names and addresses come from Google by way of a quest that may have
// been stored by anyone, so they are cleaned here before they go into a link.

import type { PlaceItem } from '../api'
import type { StopCategory } from '../types/quest'

export type BookingPlace = Pick<PlaceItem, 'name' | 'address' | 'lat' | 'lng'> & {
  phone?: PlaceItem['phone']
}

export type BookingPlatform = 'zomato' | 'swiggy' | 'eazydiner'

export interface BookingLink {
  platform: BookingPlatform
  /** On the button. */
  label: string
  /** The service's full name, for a screen reader. */
  name: string
  href: string
}

const PLATFORMS: readonly {
  platform: BookingPlatform
  label: string
  name: string
  site: string
  /** Extra words that steer the search to the table-booking pages. */
  words: string
}[] = [
  { platform: 'zomato', label: 'Zomato', name: 'Zomato', site: 'zomato.com', words: '' },
  {
    platform: 'swiggy',
    label: 'Swiggy',
    name: 'Swiggy Dineout',
    site: 'swiggy.com',
    words: 'dineout',
  },
  {
    platform: 'eazydiner',
    label: 'EazyDiner',
    name: 'EazyDiner',
    site: 'eazydiner.com',
    words: '',
  },
]

/** The stops a table can be booked at. Parks, sights and things to do are
 * not on these services. */
const BOOKABLE: ReadonlySet<StopCategory> = new Set(['restaurant', 'cafe', 'bar'])

// Roughly India. Only ever read together with an Indian PIN code: on its own
// the box also holds Nepal, Bangladesh and parts of their neighbours.
const INDIA_BOX = { south: 6.5, north: 35.7, west: 68, east: 97.5 }

/** All three services are India-only, so the links are too.
 *
 * A phone number with a country code settles it. Without one, the address
 * does: Google's ends in the country, and our own catalogue's ends in a
 * six-digit PIN code. */
export function inIndia(place: BookingPlace): boolean {
  const phone = typeof place.phone === 'string' ? place.phone.trim() : ''
  // No other country's code begins with 91.
  if (phone.startsWith('+')) return phone.replace(/[^0-9+]/g, '').startsWith('+91')
  const address = typeof place.address === 'string' ? place.address.trim() : ''
  if (/(^|,)\s*india\.?$/i.test(address)) return true
  const lastPart = address.slice(address.lastIndexOf(',') + 1)
  const inBox =
    place.lat >= INDIA_BOX.south &&
    place.lat <= INDIA_BOX.north &&
    place.lng >= INDIA_BOX.west &&
    place.lng <= INDIA_BOX.east
  return inBox && /(^|\D)[1-8]\d{5}$/.test(lastPart.trim())
}

const NAME_MAX_CHARS = 80
const AREA_MAX_CHARS = 80

/** Plain words only. Letters and digits of any script, and the few marks a
 * place name carries; nothing a search engine reads as an instruction (a
 * colon, a quote, a leading minus). */
function plainWords(text: string, maxChars: number): string {
  return text
    .normalize('NFKC')
    .replace(/[^\p{L}\p{M}\p{N}\s&'.-]/gu, ' ')
    .replace(/(^|\s)[-.']+(?=\S)/g, '$1')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, maxChars)
    .trim()
}

/** The neighbourhood and city from an address, to tell one branch of a chain
 * from another: the last three parts, without the country, a postcode, or a
 * part that is only a door or plot number ("3-6-199/1", "93/A"). A numbered
 * area keeps its number: "Sector 29", "Road 46", "5th Block". */
export function bookingArea(address: string | null | undefined): string {
  if (typeof address !== 'string') return ''
  const parts = address
    .split(',')
    .map((part) => part.replace(/(^|\D)\d{5,6}(?=\D|$)/g, '$1').trim())
    .filter((part) => /\p{L}{3}/u.test(part))
  if (parts.length > 1 && /^india\.?$/i.test(parts[parts.length - 1])) parts.pop()
  return plainWords(parts.slice(-3).join(' '), AREA_MAX_CHARS)
}

/** The links for a stop: one per service, or none when the stop is not a
 * place to eat or drink, is not in India, or has no usable name. */
export function bookingLinks(
  place: BookingPlace,
  category: StopCategory,
): BookingLink[] {
  if (!BOOKABLE.has(category) || !inIndia(place)) return []
  const name = plainWords(typeof place.name === 'string' ? place.name : '', NAME_MAX_CHARS)
  if (!name) return []
  const area = bookingArea(place.address)
  return PLATFORMS.map(({ platform, label, name: service, site, words }) => {
    const query = [name, area, words, `site:${site}`].filter(Boolean).join(' ')
    return {
      platform,
      label,
      name: service,
      href: `https://www.google.com/search?q=${encodeURIComponent(query)}`,
    }
  })
}
