// Prices in the place's own money, and miles where people use them.
// Run with `npm test`.

import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { budgetLabel, costChange, placePriceLabel, questPriceLabel, stopPriceLabel } =
  await loadSource('lib/budget.ts')
const { chargesInRupees, countryOf, distanceText, signedDistance } =
  await loadSource('lib/country.ts')
const { buildCustomQuest, withStops } = await loadSource('lib/questBuild.ts')

const snapshot = JSON.parse(
  await readFile(new URL('../scripts/curated-snapshot.json', import.meta.url), 'utf8'),
)

let made = 0
const place = (over = {}) => ({
  provider_id: `p${(made += 1)}`,
  name: 'Place',
  address: '1 Main St, Brooklyn, NY 11211, USA',
  lat: 40.7,
  lng: -73.95,
  distance_meters: 400,
  ...over,
})
const range = (currency, start, end = null) => ({
  price_range_local: { currency, start, end },
})
const LONDON = { address: '7 Boundary St, London E2 7JE, UK' }
const DELHI = { address: 'Connaught Place, New Delhi, India' }
const stop = (over, inr = [null, null]) => ({
  place: place(over),
  category: 'restaurant',
  time_block_start: '19:00',
  time_block_end: '20:00',
  why_this_place: 'Nice.',
  est_cost_per_person_min_inr: inr[0],
  est_cost_per_person_max_inr: inr[1],
})
const quest = (stops, over = {}) => ({ total_cost_estimate: 'mid', stops, ...over })

test('the country comes from the server, else the address, else the phone', () => {
  assert.equal(countryOf(place({ country: 'FR' })), 'FR')
  assert.equal(countryOf(place()), 'US')
  assert.equal(countryOf(place(LONDON)), 'GB')
  assert.equal(countryOf(place({ address: '1 Rue', phone: '+91 80 4123 4567' })), 'IN')
  assert.equal(countryOf(place({ address: '1 Rue, Paris, France', phone: '+33 1 40 00' })), 'other')
  assert.equal(countryOf(place({ address: 'Bandra West, Mumbai' })), null)
  assert.equal(countryOf({}), null)
})

test('every curated quest still counts as priced in rupees', () => {
  const quests = snapshot.cities.flatMap((city) => city.quests)
  const places = quests.flatMap((q) => q.stops.map((s) => s.place))
  assert.ok(places.length > 50)
  assert.ok(places.every(chargesInRupees))
})

test('a price is shown in the money the place charges in', () => {
  const label = (over) => placePriceLabel(place(over))
  assert.equal(label(range('USD', 20, 30)), '≈$20–30')
  assert.equal(label({ ...LONDON, ...range('GBP', 20, 30) }), '≈£20–30')
  assert.equal(label(range('EUR', 10, 20)), '≈€10–20')
  assert.equal(label(range('JPY', 1000, 2000)), '≈¥1,000–2,000')
  assert.equal(label(range('AED', 50, 100)), '≈AED 50–100')
  assert.equal(label(range('USD', 100)), '$100+')
  assert.equal(label(range('USD', 1, 10)), 'under $10')
  assert.equal(label({ ...DELHI, price_range_start_inr: 400, price_range_end_inr: 800 }), '≈₹400–800')
  assert.equal(label({ ...DELHI, price_range_start_inr: 1, price_range_end_inr: 200 }), 'under ₹200')
})

test('with no amount, a place abroad shows how dear it is and never rupees', () => {
  // As the server used to send it: a rupee band made up from the price level.
  assert.equal(stopPriceLabel(stop({ price_level: 2 }, [350, 900])), '$$')
  assert.equal(stopPriceLabel(stop({ ...LONDON, price_level: 2 }, [350, 900])), '££')
  assert.equal(stopPriceLabel(stop({ country: 'IT', price_level: 3 }, [900, 1800])), '€€€')
  assert.equal(stopPriceLabel(stop({ price_level: 0 }, [0, 0])), 'Free')
  assert.equal(stopPriceLabel(stop({}, [100, 350])), null)
  assert.equal(stopPriceLabel(stop({ ...DELHI, price_level: 2 }, [350, 900])), '≈₹350–900')
})

test('a broken currency from a shared quest is ignored, not a crash', () => {
  assert.equal(placePriceLabel(place(range('<b>', 1, 2))), null)
})

test('an outing is added up only when that is honest', () => {
  const dinner = stop(range('USD', 20, 30))
  const drinks = stop(range('USD', 10, 20))
  const park = stop({})
  assert.equal(questPriceLabel(quest([dinner, drinks, park])), '≈$30–50')
  assert.equal(questPriceLabel(quest([dinner, stop(range('USD', 100))])), '$120+')
  // A stop that costs money but does not say how much would make it too low.
  assert.equal(questPriceLabel(quest([dinner, stop({ price_level: 2 })])), null)
  assert.equal(questPriceLabel(quest([dinner, stop(range('CAD', 10, 20))])), null)
  assert.equal(questPriceLabel(quest([park])), null)
  // An old quest abroad has a rupee total saved in it.
  const old = quest([stop({ price_level: 2 }, [350, 900])], {
    est_total_per_person_min_inr: 350,
    est_total_per_person_max_inr: 900,
  })
  assert.equal(questPriceLabel(old), null)
  assert.equal(budgetLabel(old), '$$ Mid')
})

test('a total in rupees has no stray rupee in it', () => {
  const inDelhi = (min, max) =>
    questPriceLabel(quest([stop(DELHI)], { est_total_per_person_min_inr: min, est_total_per_person_max_inr: max }))
  // Dinner for 400 to 1,200, then ice cream for "1 to 200".
  assert.equal(inDelhi(401, 1400), '≈₹400–1,400')
  assert.equal(inDelhi(950, 3100), '≈₹950–3,100')
  assert.equal(inDelhi(255, 255), '≈₹260')
  assert.equal(inDelhi(1, 200), 'under ₹200')
  assert.equal(inDelhi(0, 0), 'Free')
  assert.equal(inDelhi(null, null), null)
})

test('budget marks follow the place', () => {
  assert.equal(budgetLabel(quest([stop(DELHI)])), '₹₹ Mid')
  assert.equal(budgetLabel(quest([stop(LONDON)], { total_cost_estimate: 'splurge' })), '£££ Splurge')
  assert.equal(budgetLabel(quest([stop({ country: 'DE' })], { total_cost_estimate: 'cheap' })), '€ Cheap')
  assert.equal(budgetLabel(quest([])), '₹₹ Mid')
})

test('a swap says what it changes in the same money', () => {
  const from = stop(range('USD', 20, 30))
  assert.deepEqual(costChange(from, stop(range('USD', 40, 50)), 0), { amount: 20, label: '+$20' })
  assert.deepEqual(costChange(from, stop(range('USD', 10, 20)), 0), { amount: -10, label: '-$10' })
  // The older server still sends a rupee figure for places abroad.
  assert.equal(costChange(stop({ price_level: 2 }), stop({ price_level: 3 }), 725), null)
  assert.equal(costChange(from, stop({ price_level: 0 }), 0), null)
  assert.deepEqual(costChange(stop(DELHI), stop(DELHI), 725), { amount: 725, label: '+₹725' })
  assert.equal(costChange(stop(DELHI), stop(DELHI), 0), null)
})

test('miles in the US and the UK, metric everywhere else', () => {
  assert.equal(distanceText(1609, place()), '1.0 mi')
  assert.equal(distanceText(800, place(LONDON)), '0.5 mi')
  assert.equal(distanceText(100, place()), '330 ft')
  assert.equal(distanceText(100, place(LONDON)), '110 yd')
  assert.equal(distanceText(850, place(DELHI)), '850m')
  assert.equal(distanceText(1200, place({ country: 'FR' })), '1.2km')
  assert.equal(distanceText(1200, place({ address: 'Bandra West, Mumbai' })), '1.2km')
  assert.equal(signedDistance(-1609, place()), '-1.0 mi')
  assert.equal(signedDistance(300, place(DELHI)), '+300m')
  assert.equal(signedDistance(0, place(DELHI)), '0m')
})

test('building and editing a quest abroad never writes rupees into it', () => {
  const places = [
    place({ price_level: 3, types: ['restaurant'], ...range('USD', 50, 100) }),
    place({ price_level: 3, types: ['bar'], ...range('USD', 30, 50) }),
  ]
  const built = buildCustomQuest({
    places, occasion: 'date', dayPart: 'evening', area: 'Brooklyn',
  })
  assert.ok(built.stops.every((s) => s.est_cost_per_person_min_inr === null))
  assert.equal(built.est_total_per_person_min_inr, null)
  assert.equal(built.total_cost_estimate, 'splurge')
  assert.equal(questPriceLabel(built), '≈$80–150')
  const shorter = withStops(built, built.stops.slice(0, 1))
  assert.equal(shorter.est_total_per_person_min_inr, null)
  assert.equal(questPriceLabel(shorter), '≈$50–100')
})
