// The schedule maths behind editing a quest. Run with `npm test`.
//
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  FILM_MINUTES,
  addMinutes,
  buildCustomQuest,
  durationMinutes,
  insertStopAfter,
  optionsWithMinutes,
  removeStop,
  reorderStops,
  replaceStop,
  searchedOption,
  travelLeg,
} = await loadSource('lib/questBuild.ts')
const { NOT_A_JOKE } = await loadSource('lib/museumNames.ts')

/** A place `km` north of the origin. */
const place = (id, km, types = ['cafe']) => ({
  provider_id: id,
  name: id,
  address: '',
  lat: km / 111.195,
  lng: 0,
  distance_meters: 0,
  types,
})

const stop = (id, km, start, end, minutes = null, mode = null) => ({
  place: place(id, km),
  category: 'cafe',
  time_block_start: `${start}:00`,
  time_block_end: `${end}:00`,
  travel_to_next_minutes: minutes,
  travel_mode: mode,
  why_this_place: 'A good one.',
})

/** Four stops 2 km apart with hand-written hops. Geometry would call every one
 * of them a 6 minute drive, so a hop that was kept is easy to tell from one
 * that was worked out again. */
const handMade = () => ({
  id: 'q',
  title: 't',
  occasion: 'date',
  stops: [
    stop('a', 0, '17:00', '17:30', 21, 'walking'),
    stop('b', 2, '17:51', '18:51', 22, 'walking'),
    stop('c', 4, '19:13', '19:43', 23, 'walking'),
    stop('d', 6, '20:06', '20:46'),
  ],
  total_duration_minutes: 226,
  total_cost_estimate: 'mid',
  narrative: '',
  created_at: '',
})

const newStop = (id, km) => stop(id, km, '00:00', '00:40')

const hops = (quest) =>
  quest.stops
    .slice(0, -1)
    .map(
      (from, i) =>
        `${from.place.provider_id}>${quest.stops[i + 1].place.provider_id} ` +
        `${from.travel_to_next_minutes} ${from.travel_mode}`,
    )

const computed = (quest, i) => {
  const leg = travelLeg(quest.stops[i], quest.stops[i + 1])
  return `${quest.stops[i].place.provider_id}>${quest.stops[i + 1].place.provider_id} ${leg.minutes} ${leg.mode}`
}

/** Starts at the same time, and every stop begins one hop after the last ends. */
function assertChains(quest) {
  assert.equal(quest.stops[0].time_block_start, '17:00:00')
  for (let i = 0; i + 1 < quest.stops.length; i += 1) {
    assert.equal(
      quest.stops[i + 1].time_block_start,
      addMinutes(quest.stops[i].time_block_end, quest.stops[i].travel_to_next_minutes),
      `start of stop ${i + 2}`,
    )
  }
  const last = quest.stops.at(-1)
  assert.equal(last.travel_to_next_minutes, null)
  assert.equal(last.travel_mode, null)
  assert.equal(
    quest.total_duration_minutes,
    durationMinutes('17:00:00', last.time_block_end),
  )
}

test('removing a middle stop works out only the hop that joins its neighbours', () => {
  const quest = removeStop(handMade(), 1)

  assert.deepEqual(hops(quest), [computed(quest, 0), 'c>d 23 walking'])
  assert.equal(computed(quest, 0), 'a>c 11 driving')
  assertChains(quest)
})

test('removing the first stop keeps the other hops and the start time', () => {
  const quest = removeStop(handMade(), 0)

  assert.deepEqual(hops(quest), ['b>c 22 walking', 'c>d 23 walking'])
  assertChains(quest)
})

test('removing the last stop moves nothing before it', () => {
  const before = handMade()
  const quest = removeStop(before, 3)

  assert.deepEqual(hops(quest), ['a>b 21 walking', 'b>c 22 walking'])
  assert.deepEqual(
    quest.stops.map((s) => s.time_block_start),
    before.stops.slice(0, 3).map((s) => s.time_block_start),
  )
  assertChains(quest)
})

test('adding a stop works out the hops to and from it, and no others', () => {
  const quest = insertStopAfter(handMade(), 1, newStop('new', 3))

  assert.deepEqual(hops(quest), [
    'a>b 21 walking',
    computed(quest, 1),
    computed(quest, 2),
    'c>d 23 walking',
  ])
  assertChains(quest)
})

test('adding at the end keeps every existing hop', () => {
  const quest = insertStopAfter(removeStop(handMade(), 3), 2, newStop('new', 6))

  assert.deepEqual(hops(quest).slice(0, 2), ['a>b 21 walking', 'b>c 22 walking'])
  assert.equal(hops(quest)[2], computed(quest, 2))
  assertChains(quest)
})

test('swapping a stop works out the two hops beside it', () => {
  const quest = replaceStop(handMade(), 2, newStop('new', 4.2))

  assert.deepEqual(hops(quest), ['a>b 21 walking', computed(quest, 1), computed(quest, 2)])
  assertChains(quest)
})

test('swapping the first stop keeps the start time and the later hops', () => {
  const replacement = stop('new', 0.1, '17:00', '17:30')
  const quest = replaceStop(handMade(), 0, replacement)

  assert.deepEqual(hops(quest), [computed(quest, 0), 'b>c 22 walking', 'c>d 23 walking'])
  assertChains(quest)
})

test('reordering keeps hops between stops that stay neighbours, either way round', () => {
  // a b c d -> b a c d: a and b only change places; a>c is new.
  const quest = reorderStops(handMade(), 1, 0)

  assert.deepEqual(hops(quest), ['b>a 21 walking', computed(quest, 1), 'c>d 23 walking'])
  assertChains(quest)
})

test('a hop with no stored time is worked out', () => {
  const before = handMade()
  before.stops[2] = { ...before.stops[2], travel_to_next_minutes: null, travel_mode: null }

  const quest = removeStop(before, 0)

  assert.deepEqual(hops(quest), ['b>c 22 walking', computed(quest, 1)])
  assertChains(quest)
})

test('the hand-written walk from Charminar to Hotel Shadab survives edits', () => {
  const at = (id, lat, lng, minutes = null, mode = null) => ({
    ...stop(id, 0, '17:00', '17:30', minutes, mode),
    place: { ...place(id, 0), lat, lng },
  })
  // The curated stops, 816 m apart in a straight line: past the walking limit.
  const charminar = at('charminar', 17.3616, 78.4747, 10, 'walking')
  const shadab = at('shadab', 17.3689, 78.4755, 11, 'walking')
  assert.equal(travelLeg(charminar, shadab).mode, 'driving')

  const quest = {
    ...handMade(),
    stops: [charminar, shadab, at('nimrah', 17.3614, 78.4741)],
  }
  const another = at('new', 17.365, 78.476)
  const edits = {
    'add after the second stop': insertStopAfter(quest, 1, another),
    'add at the end': insertStopAfter(quest, 2, another),
    'swap the last stop': replaceStop(quest, 2, another),
    'remove the last stop': removeStop(quest, 2),
    'move the last stop first': reorderStops(quest, 2, 0),
    'swap the two around': reorderStops(quest, 1, 0),
  }

  for (const [edit, edited] of Object.entries(edits)) {
    const from = edited.stops.findIndex(
      (s, i) =>
        ['charminar', 'shadab'].includes(s.place.provider_id) &&
        ['charminar', 'shadab'].includes(edited.stops[i + 1]?.place.provider_id),
    )
    assert.notEqual(from, -1, edit)
    assert.equal(edited.stops[from].travel_to_next_minutes, 10, edit)
    assert.equal(edited.stops[from].travel_mode, 'walking', edit)
  }
})

test('an edit leaves the quest it was made from untouched', () => {
  const before = handMade()
  const copy = structuredClone(before)

  removeStop(before, 1)
  insertStopAfter(before, 0, newStop('new', 1))
  replaceStop(before, 1, newStop('other', 2.5))
  reorderStops(before, 0, 2)

  assert.deepEqual(before, copy)
})

// ── A night out that ends at a bar and stays there ───────────────────────────

/** Dinner, then a bar 6 minutes away for far longer than a bar usually takes. */
const nightOut = (from = '21:06', until = '00:15') => ({
  ...handMade(),
  occasion: 'friends',
  origin: 'generated',
  outing_date: '2026-12-31',
  stops: [
    { ...stop('dinner', 0, '20:00', '21:00', 6, 'driving'), category: 'restaurant' },
    { ...stop('bar', 2, from, until), category: 'bar' },
  ],
  total_duration_minutes: durationMinutes('20:00', until),
})

const times = (quest) =>
  quest.stops.map(
    (s) =>
      `${s.place.provider_id} ${s.time_block_start.slice(0, 5)}-${s.time_block_end.slice(0, 5)}`,
  )

test('a bar moved off the end takes a bar’s usual time, and gets its long stay back', () => {
  const planned = nightOut()

  for (const moved of [reorderStops(planned, 1, 0), reorderStops(planned, 0, 1)]) {
    assert.deepEqual(times(moved), ['bar 20:00-20:45', 'dinner 20:51-21:51'])
    assert.equal(moved.total_duration_minutes, 111)
    // Either arrow undoes it, to the minute and with nothing left behind.
    assert.deepEqual(reorderStops(moved, 0, 1).stops, planned.stops)
    assert.deepEqual(reorderStops(moved, 1, 0).stops, planned.stops)
    assert.deepEqual(times(removeStop(moved, 1)), ['bar 20:00-00:15'])
  }
})

test('a stop put in before a long stay at a bar does not move its end', () => {
  const cafe = insertStopAfter(nightOut(), 0, newStop('cafe', 1))
  assert.deepEqual(times(cafe), ['dinner 20:00-21:00', 'cafe 21:03-21:43', 'bar 21:46-00:15'])

  // Moved up and down again with the cafe there, it still ends when it did.
  assert.deepEqual(times(reorderStops(reorderStops(cafe, 2, 1), 1, 2)), times(cafe))

  // A film that ends when the bar did leaves the usual time for the bar.
  const film = insertStopAfter(nightOut(), 0, stop('film', 1, '00:00', '03:10'))
  assert.deepEqual(times(film).slice(1), ['film 21:03-00:13', 'bar 00:16-01:01'])

  // Taken out again, whatever it was, the bar is as it was planned.
  for (const night of [cafe, film]) {
    assert.deepEqual(removeStop(night, 1).stops, nightOut().stops)
  }
})

test('what goes before the bar takes no midnight away, and makes no other night longer', () => {
  assert.deepEqual(times(removeStop(nightOut(), 0)), ['bar 20:00-00:15'])
  assert.deepEqual(times(removeStop(nightOut('21:06', '00:00'), 0)), ['bar 20:00-00:00'])

  // From nine the usual time at a bar is enough to be there at midnight.
  const late = nightOut('23:20', '00:05')
  assert.deepEqual(times(removeStop(late, 0)), ['bar 20:00-00:05'])

  const anotherDay = { ...late, outing_date: '2026-12-29' }
  assert.deepEqual(times(removeStop(anotherDay, 0)), ['bar 20:00-20:45'])
  const usualNight = { ...nightOut('21:06', '23:06'), outing_date: '2026-12-29' }
  assert.deepEqual(times(removeStop(usualNight, 0)), ['bar 20:00-22:00'])
  const cafe = insertStopAfter(usualNight, 0, newStop('cafe', 1))
  assert.deepEqual(times(cafe).slice(1), ['cafe 21:03-21:43', 'bar 21:46-23:06'])
  // Two hours again without the cafe, and with another dinner before it.
  assert.deepEqual(times(removeStop(cafe, 1))[1], 'bar 21:06-23:06')
  const barOnly = removeStop(usualNight, 0)
  const dinner = stop('dinner', 0, '00:00', '01:00')
  assert.deepEqual(times(reorderStops(insertStopAfter(barOnly, 0, dinner), 1, 0)), [
    'dinner 20:00-21:00',
    'bar 21:06-23:06',
  ])
})

test('a stop added after a long stay at a bar leaves it alone until it is moved before it', () => {
  const late = insertStopAfter(nightOut(), 1, newStop('late', 3))
  assert.deepEqual(times(late).slice(1), ['bar 21:06-00:15', 'late 00:18-00:58'])
  assert.deepEqual(times(removeStop(late, 2)), times(nightOut()))
  assert.deepEqual(times(reorderStops(late, 2, 1)).slice(1), [
    'late 21:09-21:49',
    'bar 21:52-00:15',
  ])
})

test('a bar swapped in stays as long as the server says it can', () => {
  const other = { ...stop('other', 2, '21:06', '23:00'), category: 'bar' }
  assert.deepEqual(times(replaceStop(nightOut(), 1, other))[1], 'other 21:06-23:00')
})

test('a bar on a quest made by hand keeps the time it was given', () => {
  for (const origin of ['curated', 'custom', undefined]) {
    const quest = { ...nightOut(), origin }
    assert.deepEqual(times(reorderStops(quest, 1, 0)), ['bar 20:00-23:09', 'dinner 23:15-00:15'])
    assert.deepEqual(times(removeStop(quest, 0)), ['bar 20:00-23:09'])
  }
})

test('the sheet says a night that ends at a long stay ends when it did', () => {
  // The server starts one that is swapped in where the old one started.
  const option = {
    ...stop('cafe', 1, '20:00', '20:40'),
    delta: { cost_change: 0, time_change_minutes: 43, distance_change_meters: 0 },
  }
  const added = (quest, index, adding) =>
    optionsWithMinutes(quest, index, adding, [option])[0].delta.time_change_minutes

  assert.equal(added(nightOut(), 0, true), 0)
  assert.equal(added(nightOut(), 0, false), 0)
  // After the bar, on a night with a bar like any other and on a quest made by
  // hand, the server's minutes are right.
  assert.equal(added(nightOut(), 1, true), 43)
  assert.equal(added(nightOut('21:06', '21:51'), 0, true), 43)
  assert.equal(added({ ...nightOut(), origin: 'curated' }, 0, true), 43)
})

test('editing a night out leaves the plan it was made from untouched', () => {
  const before = nightOut()
  const copy = structuredClone(before)

  reorderStops(reorderStops(before, 1, 0), 0, 1)
  removeStop(before, 0)
  insertStopAfter(before, 0, newStop('cafe', 1))

  assert.deepEqual(before, copy)
})

test('a film on a hand-built quest gets a film’s length, other activities do not', () => {
  const quest = buildCustomQuest({
    places: [
      place('film', 0, ['movie_theater', 'point_of_interest']),
      place('lanes', 0.1, ['bowling_alley']),
      // A mall with screens is still a mall.
      place('mall', 0.2, ['shopping_mall', 'movie_theater']),
    ],
    occasion: 'friends',
    dayPart: 'evening',
    area: '',
  })

  assert.deepEqual(
    quest.stops.map((s) => durationMinutes(s.time_block_start, s.time_block_end)),
    [FILM_MINUTES, 60, 60],
  )
})

test('a court picked by hand is a 60 minute activity with a booking note', () => {
  const club = {
    ...place('club', 0, ['gym', 'cafe', 'athletic_field']),
    primary_type: 'sports_club',
  }
  const tagsOnly = place('hall', 0.1, ['athletic_field', 'sports_activity_location'])
  const lanes = {
    ...place('lanes', 0.2, ['bowling_alley', 'sports_activity_location']),
    primary_type: 'bowling_alley',
  }
  // A park with a court is still a park.
  const park = {
    ...place('park', 0.3, ['sports_activity_location', 'park']),
    primary_type: 'park',
  }
  const quest = buildCustomQuest({
    places: [club, tagsOnly, lanes, park],
    occasion: 'friends',
    dayPart: 'evening',
    area: '',
  })

  assert.deepEqual(
    quest.stops.map((s) => s.category),
    ['activity', 'activity', 'activity', 'attraction'],
  )
  assert.deepEqual(
    quest.stops
      .slice(0, 3)
      .map((s) => durationMinutes(s.time_block_start, s.time_block_end)),
    [60, 60, 60],
  )
  const notes = quest.stops.map((s) => s.why_this_place.includes('Call ahead to book a court.'))
  assert.deepEqual(notes, [true, true, false, false])
})

test('a place to play picked by hand is a 60 minute activity, not a court', () => {
  const room = { ...place('room', 0, ['amusement_center']), primary_type: 'amusement_center' }
  const studio = { ...place('studio', 0.1, ['art_studio']), primary_type: 'art_studio' }
  const tag = {
    ...place('tag', 0.2, [
      'adventure_sports_center',
      'amusement_center',
      'sports_complex',
      'sports_activity_location',
    ]),
    primary_type: 'adventure_sports_center',
  }
  // A cafe with an arcade tag stays a cafe, and an arcade with a cafe tag plays.
  const cafe = { ...place('cafe', 0.3, ['video_arcade', 'cafe']), primary_type: 'cafe' }
  const arcade = {
    ...place('arcade', 0.4, ['cafe', 'amusement_center']),
    primary_type: 'amusement_center',
  }
  const quest = buildCustomQuest({
    places: [room, studio, tag, cafe, arcade],
    occasion: 'friends',
    dayPart: 'evening',
    area: '',
  })

  assert.deepEqual(
    quest.stops.map((s) => s.category),
    ['activity', 'activity', 'activity', 'cafe', 'activity'],
  )
  assert.deepEqual(
    [0, 1, 2].map((i) =>
      durationMinutes(quest.stops[i].time_block_start, quest.stops[i].time_block_end),
    ),
    [60, 60, 60],
  )
  assert.ok(quest.stops.every((s) => !s.why_this_place.includes('Call ahead to book a court.')))
})

test('a cinema whose other tags come first still gets the length of a film', () => {
  const cinema = {
    ...place('cinema', 0, ['shopping_mall', 'restaurant', 'movie_theater']),
    primary_type: 'movie_theater',
  }
  const quest = buildCustomQuest({
    places: [cinema, place('cafe', 0.1)],
    occasion: 'friends',
    dayPart: 'evening',
    area: '',
  })

  const [film] = quest.stops
  assert.equal(film.category, 'activity')
  assert.equal(durationMinutes(film.time_block_start, film.time_block_end), FILM_MINUTES)
})

// ── Places someone searched for ─────────────────────────────────────────────

test('a searched place takes the slot, the time the old stop had, and its own kind', () => {
  const quest = handMade()
  // 3 km out, between b's neighbours at 0 and 4 km: a 9 and a 3 minute drive.
  const option = searchedOption(quest, 1, false, place('found', 3))
  assert.equal(option.category, 'cafe')
  assert.equal(option.time_block_start, '17:39:00')
  assert.equal(durationMinutes(option.time_block_start, option.time_block_end), 60)
  assert.equal(option.travel_to_next_minutes, 3)
  // Was 6 (worked out) + 60 + 22 (as written); is 9 + 60 + 3.
  assert.equal(option.delta.time_change_minutes, -16)
  // On the straight line between its neighbours: no detour either way.
  assert.ok(Math.abs(option.delta.distance_change_meters) < 1)
})

test('a searched place of another kind takes its own time', () => {
  const dinner = searchedOption(handMade(), 0, false, place('r', 0, ['restaurant']))
  assert.equal(dinner.category, 'restaurant')
  assert.equal(durationMinutes(dinner.time_block_start, dinner.time_block_end), 60)
  assert.equal(dinner.time_block_start, '17:00:00')
  const film = searchedOption(handMade(), 1, false, place('m', 2, ['movie_theater']))
  assert.equal(durationMinutes(film.time_block_start, film.time_block_end), FILM_MINUTES)
})

test('a searched place can be added in the middle or at the end', () => {
  const quest = handMade()
  const middle = searchedOption(quest, 0, true, place('found', 1))
  // 3 + 40 + 3 minutes, in place of the 21 minute walk.
  assert.equal(middle.delta.time_change_minutes, 25)
  assert.ok(Math.abs(middle.delta.distance_change_meters) < 1)
  const end = searchedOption(quest, 3, true, place('last', 7))
  assert.equal(end.travel_to_next_minutes, null)
  assert.equal(end.time_block_start, '20:49:00')
  assert.equal(end.delta.time_change_minutes, 43)
  assert.equal(insertStopAfter(quest, 3, end).stops.length, 5)
})

test('a searched place is priced like any other, and says nothing it does not know', () => {
  const quest = handMade()
  quest.stops[1] = {
    ...quest.stops[1],
    est_cost_per_person_min_inr: 200,
    est_cost_per_person_max_inr: 400,
  }
  const priced = { ...place('p', 2), price_range_start_inr: 400, price_range_end_inr: 800 }
  assert.equal(searchedOption(quest, 1, false, priced).delta.cost_change, 300)
  const unpriced = searchedOption(quest, 1, false, place('u', 2))
  assert.equal(unpriced.delta.cost_change, 0)
  assert.equal(unpriced.est_cost_per_person_min_inr, null)
})

test('a searched place keeps the move only where that can be done', () => {
  const quest = handMade()
  const keeps = (move, name, ...types) => {
    quest.stops[1] = { ...quest.stops[1], move }
    return searchedOption(quest, 1, false, place(name, 2, types)).move === move
  }
  assert.ok(keeps('order_drinks', 'c', 'cafe'))
  assert.ok(!keeps('order_drinks', 'r', 'restaurant'))
  assert.ok(keeps('order_meal', 'r', 'restaurant'))
  assert.ok(!keeps('order_meal', 'c', 'cafe'))
  // As Google tags a pizzeria that serves drinks.
  const pizzeria = { ...place('p', 2, ['pizza_restaurant', 'bar', 'restaurant']), primary_type: 'pizza_restaurant' }
  quest.stops[1] = { ...quest.stops[1], move: 'order_meal' }
  assert.equal(searchedOption(quest, 1, false, pizzeria).move, 'order_meal')
  // A bill comes anywhere that serves something, and a scoop is a dessert.
  for (const type of ['cafe', 'bar', 'restaurant', 'ice_cream_shop']) assert.ok(keeps('loser_pays', 'x', type), type)
  assert.ok(!keeps('loser_pays', 'x', 'park'))
  assert.ok(keeps('two_spoons', 'x', 'dessert_shop'))
  assert.ok(!keeps('two_spoons', 'x', 'bar'))

  assert.ok(keeps('pick_a_book', 'x', 'book_store'))
  assert.ok(keeps('pick_a_book', 'Old Town Books', 'store'))
  for (const type of ['gym', 'cafe', 'library']) assert.ok(!keeps('pick_a_book', 'x', type), type)
  assert.ok(!keeps('pick_a_book', 'The Book Cafe', 'cafe'))

  assert.ok(keeps('fake_tour', 'x', 'history_museum', 'tourist_attraction'))
  assert.ok(keeps('fake_tour', 'x', 'art_gallery'))
  for (const type of ['park', 'zoo', 'aquarium']) assert.ok(!keeps('fake_tour', 'x', type), type)
  assert.ok(!keeps('fake_tour', 'The Museum Cafe', 'cafe'))
  // Nobody makes up stories there.
  for (const name of ['War Museum', 'Holocaust Museum', 'Gandhi Smriti', 'City Memorial', 'Museum of Tribal Art']) {
    assert.ok(!keeps('fake_tour', name, 'museum'), name)
  }
  assert.ok(keeps('fake_tour', 'Victoria Memorial', 'museum'))
  assert.ok(!keeps('fake_tour', 'x', 'museum', 'hindu_temple'))

  for (const type of ['bowling_alley', 'video_arcade', 'tennis_court']) assert.ok(keeps('play_for_it', 'x', type), type)
  assert.ok(keeps('play_for_it', 'Corner Pocket Snooker', 'cafe'))
  for (const type of ['movie_theater', 'spa', 'shopping_mall']) assert.ok(!keeps('play_for_it', 'x', type), type)
  assert.ok(!keeps('play_for_it', 'Hotel with a pool', 'lodging'))

  assert.equal('move' in searchedOption(quest, 1, true, place('added', 3)), false)
  assert.equal('move' in searchedOption(quest, 0, false, place('plain', 0)), false)
})

test('the museums nobody jokes in are the same here as on the server', () => {
  const source = readFileSync(new URL('../../backend/quest_cards.py', import.meta.url), 'utf8')
  const words = (name) => {
    const [, body] = source.split(`${name} = re.compile(`)
    return [...body.split('re.IGNORECASE')[0].matchAll(/r"([^"]*)"/g)].map(([, part]) => part).join('')
  }
  assert.equal(NOT_A_JOKE.source, new RegExp(words('_NOT_A_JOKE_RE')).source)
  assert.equal(words('_MEMORIAL_RE'), String.raw`(?<!\bvictoria )\bmemorial\b`)
})

test('what a card is about comes back with the next place where it can be done', () => {
  const swap = (card, moves, index, name, ...types) => {
    const quest = handMade()
    const stops = moves.map((move, i) => ({ ...quest.stops[i], ...(move && { move }) }))
    const option = { ...newStop(name, index * 2), place: place(name, index * 2, types) }
    return replaceStop({ ...quest, card, stops }, index, option).stops.map((s) => s.move)
  }
  // The bookshop was swapped for a cafe, and a bookshop is put back.
  const after = [undefined, 'swap_books', 'two_spoons']
  assert.deepEqual(swap('one_book_each', after, 0, 'x', 'cafe'), after)
  assert.deepEqual(swap('one_book_each', after, 0, 'x', 'book_store'), ['pick_a_book', 'swap_books', 'two_spoons'])
  // It is still there: another one is only another shop.
  assert.deepEqual(swap('one_book_each', ['pick_a_book', 'swap_books'], 1, 'x', 'book_store'), ['pick_a_book', undefined])
  // No lanes any more, but a table to play at.
  assert.deepEqual(swap('loser_buys_dessert', ['play_for_it', 'loser_pays'], 0, 'x', 'cafe'), ['play_at_the_table', 'loser_pays'])
  assert.deepEqual(swap('blind_order', ['order_meal', 'worst_order_pays'], 0, 'x', 'cafe'), ['order_drinks', 'worst_order_pays'])
  assert.deepEqual(swap('fake_museum_tour', ['fake_tour', 'best_lie_wins'], 0, 'War Museum', 'museum'), [undefined, 'best_lie_wins'])
  // Only on a quest made from a card we know.
  for (const card of [undefined, null, 'constructor']) {
    assert.deepEqual(swap(card, [undefined, undefined], 0, 'x', 'book_store'), [undefined, undefined])
  }
})
