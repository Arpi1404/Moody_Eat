// The quests on the cards: their words, and the day and time each is offered
// with. Run with `npm test`.
import assert from 'node:assert/strict'
import { readFileSync, statSync } from 'node:fs'
import test, { afterEach } from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  CARDS,
  CardNotPlayableError,
  alsoWorthKnowing,
  cardOf,
  cardRule,
  cardStart,
  companyOf,
  moveText,
  ruleText,
  settled,
  startOffCard,
  usualCardStart,
} = await loadSource('lib/questCards.ts')
const { usualStart } = await loadSource('lib/planOptions.ts')
const { generateQuest } = await loadSource('api.ts')

const backend = (file) =>
  readFileSync(new URL(`../../backend/${file}`, import.meta.url), 'utf8')

/** The values of an enum in the server's models.py. */
function serverKeys(name) {
  const [, body] = backend('models.py').split(`class ${name}(str, Enum):`)
  return [...body.split(/\n(?=\S)/)[0].matchAll(/^ {4}(\w+) = "(\w+)"$/gm)].map(([, , key]) => key)
}

const COMPANIES = ['date', 'friends']
const MOVES = serverKeys('StopMove')
// What the later moves of each card come back to.
const FIRST = ['order_drinks', 'pick_a_book', 'play_for_it', 'fake_tour'].map((move) => ({ move }))
const moveFor = (move, occasion) => moveText({ occasion, stops: [...FIRST, { move }] }, 4)
/** Which stops of a quest made from a card have something to do. */
const played = (...moves) => {
  const quest = { occasion: 'date', card: 'one_book_each', stops: moves.map((move) => ({ move })) }
  return moves.filter((_, index) => moveText(quest, index))
}

const realFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = realFetch
})

test('the cards are those the server can plan, under the same titles', () => {
  assert.deepEqual(CARDS.map((card) => card.key).sort(), serverKeys('QuestCard').sort())
  const titles = backend('quest_cards.py')
  for (const card of CARDS) {
    assert.ok(titles.includes(`QuestCard.${card.key}: "${card.title}",`), card.key)
    assert.equal(card.name.join(' '), card.title)
  }
  assert.deepEqual(CARDS.map((card) => card.number), [1, 2, 3, 4])
})

test('every move the server hands out has words, for two and for a group', () => {
  assert.equal(MOVES.length, 13)
  for (const move of MOVES) {
    for (const occasion of COMPANIES) assert.ok(moveFor(move, occasion), `${move} ${occasion}`)
  }
  assert.equal(moveFor('pay_me', 'date'), null)
  assert.equal(moveFor('toString', 'date'), null)
  assert.equal(moveFor(undefined, 'date'), null)
  assert.equal(moveText({ occasion: 'date', stops: [] }, 0), null)
})

test('a move is left out when what it comes back to is gone, or comes later', () => {
  assert.deepEqual(played('pick_a_book', 'swap_books', 'two_spoons'), ['pick_a_book', 'swap_books', 'two_spoons'])
  // The bookshop taken out, swapped for something else, or moved down.
  assert.deepEqual(played('swap_books', 'two_spoons'), [])
  assert.deepEqual(played(undefined, 'swap_books', 'two_spoons'), [])
  assert.deepEqual(played('swap_books', 'pick_a_book', 'two_spoons'), ['pick_a_book', 'two_spoons'])
  assert.deepEqual(played('worst_order_pays', 'order_drinks', 'order_meal'), ['order_drinks', 'order_meal'])
  assert.deepEqual(played('order_meal', 'worst_order_pays'), ['order_meal', 'worst_order_pays'])
  // Nobody has lost yet.
  assert.deepEqual(played('guess_the_bill', 'loser_pays'), [])
  assert.deepEqual(played('play_at_the_table', 'loser_pays'), ['play_at_the_table', 'loser_pays'])
})

test('no plan the server makes for a card has a move that is left out', () => {
  const source = backend('quest_cards.py')
  // NAME = replace(OTHER, … move=StopMove.x …) or NAME = SomeStop(… move=StopMove.x …)
  const moves = new Map()
  for (const [, name, from, body] of source.matchAll(/^([A-Z_]+) = (?:replace\(\s*(\w+),|\w+Stop\()([\s\S]*?)\)\n(?=\S|\n)/gm)) {
    moves.set(name, /move=StopMove\.(\w+)/.exec(body)?.[1] ?? moves.get(from))
  }
  const ways = [...source.matchAll(/CardWay\((\w+), \(([\w, ]+?),?\)/g)].map(([, lead, then]) =>
    [lead, ...then.split(', ')].map((name) => moves.get(name)),
  )
  // Counted by hand: 8 + 4 + 12 + 6.
  assert.equal(ways.length, 30)
  for (const way of ways) {
    assert.ok(way.every((move) => MOVES.includes(move)), way.join(' '))
    assert.deepEqual(played(...way), way)
  }
})

test('two people are never told about the person on their left', () => {
  for (const words of [
    ...MOVES.map((move) => moveFor(move, 'date')),
    ...CARDS.map((card) => cardRule(card, 'date')),
  ]) {
    assert.doesNotMatch(words, /\bleft\b|\beveryone\b|\bvote\b|last place/i)
  }
})

test('no words name a meal, a currency or an hour', () => {
  for (const words of [
    ...MOVES.flatMap((move) => COMPANIES.map((occasion) => moveFor(move, occasion))),
    ...CARDS.flatMap((card) => [card.printed, card.cost, card.rule.two, card.rule.group]),
  ]) {
    assert.doesNotMatch(words, /breakfast|brunch|lunch|dinner|[₹$£€]|rupee|\b[ap]m\b|tonight/i)
  }
})

test('a card has a light picture, and a rule of three lines at most', () => {
  for (const card of CARDS) {
    const { size } = statSync(new URL(`../public${card.art}`, import.meta.url))
    assert.ok(size < 60_000, `${card.art} is ${size} bytes`)
    const lines = card.printed.split('\n')
    assert.ok(lines.length <= 3 && lines.every((line) => line.length <= 30), card.key)
  }
})

test('the rule and who it is for come from the card, and only from one we know', () => {
  const quest = { occasion: 'date', card: 'blind_order', stops: [{ move: 'order_meal' }] }
  assert.equal(ruleText(quest), 'You order for them, they order for you. No hints. No swapping.')
  assert.match(ruleText({ ...quest, occasion: 'friends' }), /^Everyone orders for the person on their left/)
  assert.equal(companyOf(quest), 'For two')
  assert.equal(companyOf({ ...quest, occasion: 'friends' }), 'For a group')
  for (const card of [undefined, null, '', 'free_money', 'constructor']) {
    assert.equal(cardOf(card), null)
    assert.equal(ruleText({ ...quest, card }), null)
    assert.equal(companyOf({ occasion: 'date', card }), null)
  }
  // With every stop changed until there is nothing left to play.
  assert.equal(ruleText({ ...quest, stops: [{}, { move: 'worst_order_pays' }] }), null)
  assert.equal(ruleText({ ...quest, stops: [] }), null)
})

test('next to a move, a stop only says that it is some way off, or needs booking', () => {
  assert.equal(alsoWorthKnowing('About 4 km from Shoreditch.'), 'About 4 km from Shoreditch.')
  // The server puts it last (_why in backend/quest_generator.py).
  const famous = 'One of the best-known places around here, about 12 km from Old Town.'
  assert.equal(alsoWorthKnowing(famous), 'About 12 km from Old Town.')
  assert.equal(alsoWorthKnowing('Matches the budget well, about 5 km from St. Paul.'), 'About 5 km from St. Paul.')
  assert.equal(alsoWorthKnowing('A quick ride from the previous stop, call ahead to book a court.'), 'Call ahead to book a court.')
  assert.equal(alsoWorthKnowing('Call ahead to book a court.'), 'Call ahead to book a court.')
  for (const line of ['', 'Good coffee, quiet corners.', 'About town.', 'A walk, about 5 km from ']) {
    assert.equal(alsoWorthKnowing(line), null)
  }
})

test('a question says what it leaves as it is', () => {
  const now = new Date(2026, 11, 29, 22, 15)
  assert.deepEqual(settled(now, { offset: 1, time: '18:00' }, 'date', 'mid'), [
    'Tomorrow, 6 pm',
    'Two of us',
    'Mid budget',
  ])
  assert.deepEqual(settled(now, { offset: 0, time: '18:30' }, 'friends', 'cheap'), [
    'Today, 6:30 pm',
    'A group',
    'Cheap budget',
  ])
})

test('a card is offered at its usual hour, today while that is not too late', () => {
  // 29 December 2026 is a Tuesday.
  const at = (key, day, hour, minute = 0) =>
    usualCardStart(new Date(2026, 11, day, hour, minute), cardOf(key))
  assert.deepEqual(at('blind_order', 29, 10), { offset: 0, time: '18:00' })
  assert.equal(at('blind_order', 29, 19, 10).offset, 0)
  assert.deepEqual(at('blind_order', 29, 23), { offset: 1, time: '18:00' })
  // A bookshop shuts before a restaurant does.
  assert.deepEqual(at('one_book_each', 29, 19, 10), { offset: 1, time: '18:00' })
  // Museums shut early, and on Mondays.
  assert.deepEqual(at('fake_museum_tour', 29, 8), { offset: 0, time: '11:00' })
  assert.deepEqual(at('fake_museum_tour', 29, 18), { offset: 1, time: '11:00' })
  assert.deepEqual(at('fake_museum_tour', 27, 18), { offset: 2, time: '11:00' })
  assert.deepEqual(at('fake_museum_tour', 28, 9), { offset: 1, time: '11:00' })
  // Whatever the hour, the start is still to come and not past the last one.
  for (const card of CARDS) {
    for (let minute = 0; minute < 7 * 24 * 60; minute += 25) {
      const now = new Date(2026, 11, 28, 0, minute)
      const { offset, time } = usualCardStart(now, card)
      const [hours, minutes] = time.split(':').map(Number)
      const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset, hours, minutes)
      assert.ok(start >= now && offset <= 2, `${card.key} ${now}`)
      assert.ok(time >= card.usual && time <= card.until, `${card.key} ${time}`)
      assert.notEqual(start.getDay(), card.notOn ?? -1)
    }
  }
})

test('a quest of their own keeps the day chosen on a card, not its time', () => {
  const now = new Date(2026, 11, 29, 12, 10)
  const museum = { offset: 4, time: '11:00' }
  assert.deepEqual(startOffCard(now, 'date', museum, 'fake_museum_tour'), usualStart(now, 'date', 4))
  assert.equal(startOffCard(now, 'date', museum, 'fake_museum_tour').offset, 4)
  assert.notEqual(startOffCard(now, 'date', museum, 'fake_museum_tour').time, '11:00')
  // What was chosen in the form itself stands, and nothing chosen is nothing.
  assert.deepEqual(startOffCard(now, 'date', museum, null), museum)
  assert.equal(startOffCard(now, 'date', null, 'fake_museum_tour'), null)
})

test('a start chosen for another card is kept as far as it does for this one', () => {
  // 29 December 2026 is a Tuesday, 4 January 2027 a Monday.
  const now = new Date(2026, 11, 29, 12, 10)
  const from = (key, offset, time, on = null) => cardStart(now, cardOf(key), { offset, time }, on)
  for (const card of CARDS) assert.deepEqual(cardStart(now, card, null, null), usualCardStart(now, card))
  // Dinner late on Friday: so is the next card, and the museum is on Friday too.
  assert.deepEqual(from('blind_order', 3, '21:30'), { offset: 3, time: '21:30' })
  assert.deepEqual(from('loser_buys_dessert', 3, '21:30'), { offset: 3, time: '21:30' })
  assert.deepEqual(from('one_book_each', 3, '19:30'), { offset: 3, time: '19:30' })
  assert.deepEqual(from('one_book_each', 3, '21:30'), { offset: 3, time: '18:00' })
  assert.deepEqual(from('fake_museum_tour', 3, '21:30'), { offset: 3, time: '11:00' })
  assert.deepEqual(from('fake_museum_tour', 3, '15:00'), { offset: 3, time: '15:00' })
  // Today at eight: there is still time for a museum this afternoon.
  assert.deepEqual(from('fake_museum_tour', 0, '20:00'), { offset: 0, time: '12:30' })
  // Not on a Monday, nor once the day is too far gone: then as usual.
  assert.deepEqual(from('fake_museum_tour', 6, '15:00'), { offset: 0, time: '12:30' })
  const evening = new Date(2026, 11, 29, 19, 40)
  for (const [key, time] of [['fake_museum_tour', '20:00'], ['one_book_each', '21:00']]) {
    const card = cardOf(key)
    const start = cardStart(evening, card, { offset: 0, time }, 'blind_order')
    assert.deepEqual(start, usualCardStart(evening, card))
    assert.equal(start.offset, 1)
  }
  // Four o'clock was fine for a museum, but it is ten past six now, or late on
  // a Sunday, and the next start on offer is not.
  for (const later of [new Date(2026, 11, 29, 18, 10), new Date(2027, 0, 3, 22, 40)]) {
    const card = cardOf('fake_museum_tour')
    const start = cardStart(later, card, { offset: 0, time: '16:00' }, 'blind_order')
    assert.deepEqual(start, usualCardStart(later, card))
  }
  // What was chosen on the card itself stands: there are museums open late.
  assert.deepEqual(from('fake_museum_tour', 3, '20:00', 'fake_museum_tour'), { offset: 3, time: '20:00' })
  assert.deepEqual(from('fake_museum_tour', 6, '15:00', 'fake_museum_tour'), { offset: 6, time: '15:00' })
  // One that has passed since moves on.
  assert.deepEqual(from('blind_order', 0, '12:00', 'blind_order'), { offset: 0, time: '12:30' })
})

test('a card that cannot be played says why, and one the server does not know is not a plan', async () => {
  const asked = []
  const reply = (body, status = 200) => {
    globalThis.fetch = async (url, init) => {
      asked.push(JSON.parse(init.body))
      return new Response(JSON.stringify(body), { status })
    }
  }
  const play = () => generateQuest({ location: 'Soho', occasion: 'date', card: 'one_book_each' })

  const message = "We couldn't find a good bookshop in or around Soho."
  for (const code of ['card_not_here', 'card_shut_then']) {
    reply({ detail: { code, message } }, 422)
    await assert.rejects(play, (err) => {
      assert.ok(err instanceof CardNotPlayableError)
      assert.deepEqual([err.problem, err.message], [code, message])
      return true
    })
  }
  reply({ detail: { code: 'something_else', message } }, 422)
  await assert.rejects(play, (err) => !(err instanceof CardNotPlayableError) && err.message === message)
  assert.equal(asked[0].card, 'one_book_each')

  reply({ id: 'q1', stops: [] })
  await assert.rejects(play, /isn't ready to play yet/)
  reply({ id: 'q1', stops: [], card: 'one_book_each' })
  assert.equal((await play()).id, 'q1')
  // A plan without a card is taken as it comes.
  reply({ id: 'q2', stops: [] })
  assert.equal((await generateQuest({ location: 'Soho', occasion: 'date' })).id, 'q2')
})
