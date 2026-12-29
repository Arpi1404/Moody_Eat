// A total that leaves a stop out says so, without naming an amount.
// Run with `npm test`.

import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { leftOutText } = await loadSource('lib/leftOut.ts')
const { costText } = await loadSource('lib/catalogue.ts')

let made = 0
const stop = (category, primary_type, inr = null, over = {}) => ({
  place: {
    provider_id: `p${(made += 1)}`,
    name: 'Place',
    address: 'Somewhere, India',
    lat: 12.9,
    lng: 77.6,
    distance_meters: 400,
    country: 'IN',
    primary_type,
    ...over,
  },
  category,
  time_block_start: '17:00',
  time_block_end: '18:00',
  why_this_place: 'Nice.',
  est_cost_per_person_min_inr: inr?.[0] ?? null,
  est_cost_per_person_max_inr: inr?.[1] ?? null,
})

const dinner = () => stop('restaurant', 'restaurant', [200, 400])
const quest = (...stops) => {
  const priced = stops.filter((s) => s.est_cost_per_person_min_inr != null)
  const sum = (key) => priced.reduce((total, s) => total + s[key], 0)
  return {
    stops,
    total_cost_estimate: 'mid',
    est_total_per_person_min_inr: priced.length ? sum('est_cost_per_person_min_inr') : null,
    est_total_per_person_max_inr: priced.length ? sum('est_cost_per_person_max_inr') : null,
  }
}

test('a ticketed stop with no price is named', () => {
  const plan = quest(stop('attraction', 'museum'), dinner())
  assert.equal(leftOutText(plan), '+ museum ticket')
  assert.equal(costText(plan), '≈₹200–400/person + museum ticket')
})

test('each kind of stop has its own word', () => {
  const word = (category, type) => leftOutText(quest(stop(category, type), dinner()))
  assert.equal(word('activity', 'movie_theater'), '+ film ticket')
  assert.equal(word('activity', 'bowling_alley'), '+ bowling')
  assert.equal(word('activity', 'amusement_center'), '+ games')
  assert.equal(word('activity', 'amusement_park'), '+ ride tickets')
  assert.equal(word('attraction', 'zoo'), '+ zoo ticket')
  assert.equal(word('activity', 'sports_complex'), '+ court hire')
  assert.equal(word('attraction', 'art_gallery'), '+ any entry fee')
  assert.equal(word('attraction', 'tourist_attraction'), '+ any entry fee')
  assert.equal(word('restaurant', 'restaurant'), '+ meal')
  assert.equal(word('cafe', 'cafe'), '+ coffee')
  assert.equal(word('cafe', 'ice_cream_shop'), '+ dessert')
  assert.equal(word('bar', 'bar'), '+ drinks')
  assert.equal(word('activity', null), '+ activity')
})

test('places that are free to be in add nothing', () => {
  for (const type of ['park', 'beach', 'library', 'book_store', 'shopping_mall']) {
    const plan = quest(stop('attraction', type), dinner())
    assert.equal(leftOutText(plan), null, type)
    assert.equal(costText(plan), '≈₹200–400/person', type)
  }
  // A lake front Google calls a sight, and tags as a park.
  const lake = stop('attraction', 'tourist_attraction', null, {
    types: ['tourist_attraction', 'park'],
  })
  assert.equal(leftOutText(quest(lake, dinner())), null)
})

test('a sight Google also tags as a museum has a ticket', () => {
  const fort = stop('attraction', 'tourist_attraction', null, {
    types: ['tourist_attraction', 'museum'],
  })
  assert.equal(leftOutText(quest(fort, dinner())), '+ museum ticket')
})

test('a gallery is not promised a ticket, whatever else it is tagged', () => {
  const gallery = stop('other', 'art_gallery', null, { types: ['art_gallery', 'museum'] })
  assert.equal(leftOutText(quest(gallery, dinner())), '+ any entry fee')
})

test('several unpriced stops are summed up in a word or two', () => {
  const film = () => stop('activity', 'movie_theater')
  const museum = () => stop('attraction', 'museum')
  const lanes = () => stop('activity', 'bowling_alley')
  assert.equal(leftOutText(quest(film(), film(), dinner())), '+ film ticket')
  assert.equal(leftOutText(quest(museum(), film(), dinner())), '+ tickets')
  assert.equal(leftOutText(quest(lanes(), film(), dinner())), '+ bowling & film')
  const lunch = () => stop('restaurant', 'restaurant')
  assert.equal(leftOutText(quest(museum(), lunch(), dinner())), '+ ticket & meal')
  // Three things, or a sight that may be free, are not spelled out.
  assert.equal(leftOutText(quest(lanes(), film(), lunch(), dinner())), '+ other costs')
  const gallery = stop('attraction', 'art_gallery')
  assert.equal(leftOutText(quest(gallery, lunch(), dinner())), '+ other costs')
  assert.equal(leftOutText(quest(stop('attraction', 'park'), film(), dinner())), '+ film ticket')
})

test('a plan with every stop priced, or none, says nothing extra', () => {
  assert.equal(leftOutText(quest(dinner(), dinner())), null)
  // No total to qualify: the card shows the budget tier alone.
  const none = quest(stop('activity', 'bowling_alley'), stop('attraction', 'museum'))
  assert.equal(costText(none), '₹₹ Mid')
  assert.equal(leftOutText(none), null)
})

test('abroad, a total says what it leaves out too', () => {
  const abroad = (category, type, price) =>
    stop(category, type, null, {
      country: 'US',
      ...(price && { price_range_local: { currency: 'USD', start: price[0], end: price[1] } }),
    })
  const plan = {
    stops: [abroad('restaurant', 'restaurant', [20, 30]), abroad('activity', 'bowling_alley')],
    total_cost_estimate: 'mid',
  }
  assert.equal(costText(plan), '≈$20–30/person + bowling')
})

test('abroad, a plan with no total has nothing to add words to', () => {
  // A stop that costs money and does not say how much leaves no total at all.
  const priced = stop('restaurant', 'restaurant', null, {
    country: 'US',
    price_range_local: { currency: 'USD', start: 20, end: 30 },
  })
  const level = stop('restaurant', 'restaurant', null, { country: 'US', price_level: 2 })
  const lanes = stop('activity', 'bowling_alley', null, { country: 'US' })
  assert.equal(leftOutText({ stops: [priced, level, lanes], total_cost_estimate: 'mid' }), null)
})

test('a card that has you spend at a free place says so', () => {
  const played = (move, type, over) => ({
    ...stop('activity', type, null, over),
    move,
  })
  const word = (card) => leftOutText(quest(card, dinner()))
  // Everyone buys a book in "One Book Each"; browsing alone costs nothing.
  assert.equal(word(played('pick_a_book', 'book_store')), '+ a book')
  assert.equal(word(stop('activity', 'book_store')), null)
  // "Loser Buys Dessert": a mall's arcade, a snooker club, lanes in a restaurant.
  assert.equal(
    word(played('play_for_it', 'shopping_mall', { types: ['shopping_mall', 'video_arcade'] })),
    '+ games',
  )
  assert.equal(word(played('play_for_it', 'sports_complex')), '+ games')
  assert.equal(
    word(played('play_for_it', 'restaurant', { types: ['restaurant', 'bowling_alley'] })),
    '+ bowling',
  )
  assert.equal(word(played('play_for_it', 'miniature_golf_course')), '+ mini golf')
})

test('a sweet stop is not called coffee', () => {
  const word = (type, move) => leftOutText(quest({ ...stop('cafe', type), move }, dinner()))
  for (const type of ['cake_shop', 'donut_shop', 'chocolate_shop', 'candy_store', 'acai_shop'])
    assert.equal(word(type), '+ dessert')
  assert.equal(word('juice_shop'), '+ drinks')
  // A card's sweet stop can be a plain cafe.
  for (const move of ['two_spoons', 'loser_pays', 'worst_order_pays', 'two_truths'])
    assert.equal(word('cafe', move), '+ dessert')
  assert.equal(word('cafe'), '+ coffee')
})

test('temples and places with no gate add nothing', () => {
  for (const type of ['buddhist_temple', 'shinto_shrine', 'lake', 'scenic_spot', 'bridge', 'marina'])
    assert.equal(leftOutText(quest(stop('attraction', type), dinner())), null)
})

test('a hand-altered shared link prints no code and breaks nothing', () => {
  const word = (type, over) => leftOutText(quest(stop('attraction', type, null, over), dinner()))
  assert.equal(word('constructor'), '+ any entry fee')
  assert.equal(word('toString', { types: ['constructor'] }), '+ any entry fee')
  assert.equal(word('tourist_attraction', { types: 'park' }), '+ any entry fee')
  assert.equal(word('tourist_attraction', { types: {} }), '+ any entry fee')
})
