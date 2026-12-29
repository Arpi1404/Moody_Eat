// A group vote's words, times and plans. Run with `npm test`.

import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const {
  closingLabel,
  closingTime,
  dayName,
  faces,
  forVote,
  inviteMessage,
  isVotePath,
  isWhole,
  leading,
  otherPlans,
  readyMade,
  planLink,
  priceEach,
  resultMessage,
  sharedDay,
  startLabel,
  stopTime,
  voteAnswer,
  voteQuestion,
  votesText,
  whoVoted,
  whyThisOne,
  withMyVote,
} = await loadSource('lib/vote.ts')

// Thursday 24 December 2026, 11:20 in the morning.
const NOW = new Date(2026, 11, 24, 11, 20)

function stop(name, start, { category = 'restaurant', types = [], lat = 17.4 } = {}) {
  return {
    place: { provider_id: `id-${name}`, name, address: 'India', lat, lng: 78.4, types },
    category,
    time_block_start: start,
    time_block_end: start,
    travel_to_next_minutes: null,
    travel_mode: null,
  }
}

let made = 0
function plan(title, stops, more = {}) {
  made += 1
  return {
    id: `plan-${made}`,
    title,
    occasion: 'friends',
    stops,
    total_duration_minutes: 180,
    total_cost_estimate: 'mid',
    created_at: new Date(2026, 11, 1, 0, made).toISOString(),
    ...more,
  }
}

const dinner = (name, more) => stop(name, '20:00', more)
const drinks = (name) => stop(name, '21:38', { category: 'bar' })

test('only a vote has a page without the site around it', () => {
  assert.equal(isVotePath('/v/abcd2345'), true)
  for (const path of ['/', '/v', '/vote', '/q/v/', '/quests/v/']) {
    assert.equal(isVotePath(path), false, path)
  }
})

test('a day is called what people call it, and never today', () => {
  assert.equal(dayName('2026-12-24', NOW), 'Christmas Eve')
  assert.equal(dayName('2026-12-26', NOW), 'Saturday')
  assert.equal(dayName('2026-12-30', NOW), 'Wednesday')
  assert.equal(dayName('2026-12-31', NOW), "New Year's Eve")
  assert.equal(dayName('2027-01-08', NOW), 'Fri 8 Jan')
  // Opened again after the evening.
  assert.equal(dayName('2026-12-23', NOW), 'Wednesday')
  assert.equal(dayName('2026-12-09', NOW), 'Wed 9 Dec')
  for (const none of [null, undefined, '', 'Friday', '2026-12']) {
    assert.equal(dayName(none, NOW), null)
  }
  assert.equal(voteQuestion('2026-12-26', NOW), 'Saturday: which one?')
  assert.equal(voteQuestion(null, NOW), 'Which one?')
  assert.equal(voteAnswer('2026-12-26', NOW), 'Saturday: this one.')
  assert.equal(voteAnswer(null, NOW), 'This one.')
})

test('the closing time says its day only when it is another one', () => {
  assert.equal(closingLabel(new Date(2026, 11, 24, 18, 0), NOW), '6 pm')
  assert.equal(closingLabel(new Date(2026, 11, 25, 11, 0), NOW), '11 am tomorrow')
  assert.equal(closingLabel(new Date(2026, 11, 26, 16, 30), NOW), '4:30 pm on Saturday')
  assert.equal(closingLabel(new Date(2026, 11, 31, 16, 0), NOW), "4 pm on New Year's Eve")
})

test('a vote runs for a day, and is over two hours before the first plan starts', () => {
  const at = (day, start) => plan('A', [stop('X', start)], { outing_date: day })
  const closes = (...plans) => {
    const time = closingTime(plans, NOW)
    return [time.getDate(), time.getHours(), time.getMinutes()]
  }
  // With a day to spare, or no day at all: tomorrow, at a time people can say.
  assert.deepEqual(closes(at('2026-12-31', '20:00')), [25, 11, 0])
  assert.deepEqual(closes(at(undefined, '20:00')), [25, 11, 0])
  assert.deepEqual(closes(at('2026-12-01', '20:00')), [25, 11, 0])
  // Tonight: two hours before the earliest of them.
  assert.deepEqual(closes(at('2026-12-24', '20:00'), at('2026-12-24', '19:00')), [24, 17, 0])
  // Hardly any time left: half of it.
  assert.deepEqual(closes(at('2026-12-24', '13:20')), [24, 12, 20])
  assert.deepEqual(closes(at('2026-12-24', '11:30')), [24, 11, 35])
})

test('a vote never closes before it was sent, nor later than a day', () => {
  for (let minute = 1; minute < 3 * 1440; minute += 7) {
    const start = new Date(NOW.getTime() + minute * 60_000)
    const day = `2026-12-${start.getDate()}`
    const time = [start.getHours(), start.getMinutes()].map((n) => String(n).padStart(2, '0'))
    const quest = plan('A', [stop('X', time.join(':'))], { outing_date: day })
    const open = (closingTime([quest], NOW).getTime() - NOW.getTime()) / 60_000
    assert.ok(open >= 10 && open <= 1440, `${open} minutes, for a plan in ${minute}`)
    if (minute >= 240) assert.ok(minute - open >= 120, `${open} of ${minute}`)
  }
})

test('a card gives the time as the plan does, and its day when the heading cannot', () => {
  const quest = plan('A', [stop('X', '18:38')], { outing_date: '2026-12-26' })
  assert.equal(stopTime(quest.stops[0]), '6:40 pm')
  assert.equal(startLabel(quest, '2026-12-26', NOW), '6:40 pm')
  assert.equal(startLabel(quest, null, NOW), 'Sat 26 Dec, 6:40 pm')
  assert.equal(startLabel({ ...quest, outing_date: undefined }, null, NOW), '6:40 pm')
})

test('a price is per head, and a plan without one gives its tier', () => {
  const quest = plan('A', [dinner('X')])
  assert.equal(priceEach(quest), '₹₹ Mid')
  const priced = { est_total_per_person_min_inr: 800, est_total_per_person_max_inr: 1600 }
  assert.equal(priceEach({ ...quest, ...priced }), '≈₹800–1,600 each')
  const free = { est_total_per_person_min_inr: 0, est_total_per_person_max_inr: 0 }
  assert.equal(priceEach({ ...quest, ...free }), 'Free')
})

test('a plan opened from a vote leads back to it', () => {
  const { to, state } = planLink('abcd2345', 'wxyz6789')
  assert.equal(to, '/q/wxyz6789')
  assert.equal(state.from, '/v/abcd2345')
})

// ── Votes ────────────────────────────────────────────────────────────────────

const vote = (more = {}) => ({
  code: 'abcd2345',
  day: '2026-12-26',
  closes_at: '2026-12-25T11:00:00Z',
  closed: false,
  ended_early: false,
  winner: null,
  votes: 0,
  mine: null,
  my_name: '',
  maker: false,
  results: null,
  plans: [],
  ...more,
})
const counts = (...votes) => votes.map((count) => ({ votes: count, names: [] }))

test('a tap counts at once, and moving it adds no vote', () => {
  const first = withMyVote(vote({ votes: 4 }), 1)
  assert.deepEqual([first.mine, first.votes, first.results], [1, 5, null])
  const shown = vote({ votes: 5, mine: 1, results: counts(2, 3, 0) })
  const moved = withMyVote(shown, 0)
  assert.deepEqual([moved.mine, moved.votes], [0, 5])
  assert.deepEqual(moved.results.map((result) => result.votes), [3, 2, 0])
  // The vote it was made from is left alone: the server may say no.
  assert.deepEqual(shown.results.map((result) => result.votes), [2, 3, 0])
  assert.equal(withMyVote(shown, 1), shown)
})

test('the circles show you first, then the first letters of others', () => {
  const result = { votes: 6, names: ['ravi', 'Meera', 'प्रिया', '😀 Dev'] }
  assert.deepEqual(faces(result, true, 3).map((face) => face.text), ['You', 'R', 'M'])
  assert.deepEqual(faces(result, false, 9).map((face) => face.text), ['R', 'M', 'प', '😀'])
  assert.deepEqual(faces({ votes: 2, names: [] }, false, 3), [])
})

test('a screen reader hears who voted for what', () => {
  assert.equal(whoVoted({ votes: 0, names: [] }, false), 'No votes yet')
  assert.equal(whoVoted({ votes: 1, names: [] }, true), '1 vote: you')
  assert.equal(whoVoted({ votes: 2, names: ['Ravi'] }, true), '2 votes: you and Ravi')
  assert.equal(whoVoted({ votes: 5, names: ['Ravi', 'Dev'] }, true), '5 votes: you, Ravi, Dev and 2 more')
  assert.equal(whoVoted({ votes: 3, names: [] }, false), '3 votes')
  assert.equal(votesText(0), 'No votes')
})

test('the winner says why it won', () => {
  const over = (more) => whyThisOne(vote({ closed: true, winner: 0, ...more }))
  assert.equal(over({ votes: 5, results: counts(3, 2) }).text, '3 of 5 picked it')
  assert.equal(over({ votes: 4, results: counts(4, 0) }).text, 'All 4 picked it')
  assert.equal(over({ votes: 1, results: counts(1, 0) }).text, 'The only vote')
  assert.match(over({ votes: 4, results: counts(2, 2) }).text, /tie/)
  assert.match(over({ votes: 0, results: counts(0, 0) }).text, /^Nobody voted/)
  assert.equal(over({ votes: 5, results: counts(3, 2) }).byVotes, true)
})

test('a plan its maker picked over the one ahead does not say it had the votes', () => {
  const early = (more) =>
    whyThisOne(vote({ closed: true, ended_early: true, winner: 0, votes: 5, ...more }))
  assert.deepEqual(early({ results: counts(1, 4) }), {
    text: 'Picked by the person who sent it',
    byVotes: false,
  })
  assert.equal(early({ results: counts(1, 4), maker: true }).text, 'You went with this one')
  // Ended early on the plan that was ahead anyway, or on one of two level.
  assert.deepEqual(early({ results: counts(4, 1) }), { text: '4 of 5 picked it', byVotes: true })
  assert.equal(early({ votes: 4, results: counts(2, 2) }).text, '2 of 4 picked it')
  assert.equal(early({ votes: 0, results: counts(0, 0) }).byVotes, false)
})

test('the plan offered for ending a vote is the one ahead that can be opened', () => {
  const open = { id: 'a', quest: {} }
  const gone = { id: 'b', quest: null }
  assert.equal(leading(vote({ plans: [open, open, open], results: counts(1, 3, 2) })), 1)
  assert.equal(leading(vote({ plans: [open, gone, open], results: counts(1, 3, 2) })), 2)
  assert.equal(leading(vote({ plans: [open, open], results: counts(2, 2) })), 0)
  assert.equal(leading(vote({ plans: [gone, open], results: null })), 1)
})

// ── Which plans go in ────────────────────────────────────────────────────────

test('what else there is: saved plans first, then newest, each once, near ones before far', () => {
  const here = plan('This one', [dinner('Here')])
  const saved = plan('Saved', [dinner('Saved')])
  const older = plan('Older', [dinner('Older')])
  const newer = plan('Newer', [dinner('Newer')])
  const far = plan('Far away', [dinner('Far', { lat: 28.4 })])
  const copy = { ...here, id: 'a-copy' }
  // What a browser can have under a plan's key: anything that was once written.
  const broken = [null, 'x', 7, {}, { id: 'broken', title: 'No stops', stops: [], created_at: 1 }]
  const undated = { ...plan('Undated', [dinner('Undated')]), created_at: undefined }
  const titles = otherPlans(
    here,
    [far, null, saved],
    [older, ...broken, undated, here, newer, saved, copy],
  ).map((other) => other.title)
  assert.deepEqual(titles, ['Saved', 'Newer', 'Older', 'Undated', 'Far away'])
  assert.deepEqual(otherPlans(here, [], []), [])
})

test('ready-made plans: the same occasion first, none for one person, none twice', () => {
  const made = (title, occasion) => ({ ...plan(title, [dinner(title)]), occasion })
  const here = made('This one', 'friends')
  const mine = made('Mine', 'date')
  const ofCity = [
    made('A date', 'date'),
    { ...mine, id: 'the-same-places' },
    made('Alone', 'solo'),
    here,
    { id: 'broken', occasion: 'friends', stops: [] },
    made('Friends', 'friends'),
    made('A family', 'family'),
  ]
  const titles = readyMade([here, mine], ofCity).map((quest) => quest.title)
  assert.deepEqual(titles, ['Friends', 'A date', 'A family'])
  assert.deepEqual(readyMade([here], []), [])
})

test('only a whole plan can be put to a vote', () => {
  assert.equal(isWhole(plan('A', [dinner('X')])), true)
  for (const part of [null, 7, {}, { title: 'A', stops: [] }, { title: 'A', stops: [{}] }]) {
    assert.equal(isWhole(part), false)
  }
  assert.equal(isWhole({ ...plan('A', [dinner('X')]), title: undefined }), false)
  for (const time of ['time_block_start', 'time_block_end']) {
    assert.equal(isWhole(plan('A', [{ ...dinner('X'), [time]: undefined }])), false, time)
  }
})

test('plans with the same title each get a name of their own', () => {
  const titles = (...plans) => forVote(plans, NOW).map((quest) => quest.title)
  const night = 'A Night Out in the Old Town'
  // By what they are made of, when that tells them apart.
  assert.deepEqual(
    titles(
      plan(night, [stop('Lanes', '18:00', { category: 'activity', types: ['bowling_alley'] }), dinner('A')]),
      plan(night, [dinner('B'), drinks('C')]),
    ),
    ['Bowling, then dinner', 'Dinner, then drinks'],
  )
  // Else by the first place only that one goes to, without its bracket.
  assert.deepEqual(
    titles(
      plan(night, [dinner('Slate (Main Street)'), drinks('Harbour')]),
      plan(` ${night.toLowerCase()}`, [dinner('Copper'), drinks('Harbour')]),
      plan('Something else', [dinner('D')]),
    ),
    ['Dinner at Slate', 'Dinner at Copper', 'Something else'],
  )
  assert.deepEqual(
    titles(
      plan(night, [dinner('Slate'), drinks('Harbour')]),
      plan(night, [dinner('Slate'), drinks('Paper')]),
    ),
    ['Drinks at Harbour', 'Drinks at Paper'],
  )
  // "Something to do at" says nothing: the place alone.
  const something = (name) => stop(name, '18:00', { category: 'activity' })
  assert.deepEqual(
    titles(plan(night, [something('Escape')]), plan(night, [something('Go-karts')])),
    ['Escape', 'Go-karts'],
  )
  // Same places at other times.
  assert.deepEqual(titles(plan(night, [dinner('A')]), plan(night, [stop('A', '19:00')])), [
    `${night} (1)`,
    `${night} (2)`,
  ])
})

test('two plans from one card are still called what the card is', () => {
  const name = 'The Blind Order in the Old Town'
  const card = { card: 'blind_order' }
  assert.deepEqual(
    forVote(
      [
        plan(name, [dinner('Slate'), drinks('Harbour')], card),
        plan(name, [dinner('Copper'), dinner('Paper')], card),
      ],
      NOW,
    ).map((quest) => quest.title),
    ['The Blind Order at Slate', 'The Blind Order at Copper'],
  )
})

test('a day that has gone by does not go into a vote', () => {
  const on = (outing_date) => plan(`On ${outing_date}`, [dinner('A')], { outing_date, start_note: 'n' })
  const [past, today, later] = forVote([on('2026-12-23'), on('2026-12-24'), on('2026-12-31')], NOW)
  assert.deepEqual([past.outing_date, past.start_note], [undefined, undefined])
  assert.deepEqual([today.outing_date, today.start_note], ['2026-12-24', 'n'])
  assert.equal(later.outing_date, '2026-12-31')
  // Today, but it has begun.
  const begun = plan('Lunch', [stop('A', '10:00')], { outing_date: '2026-12-24' })
  assert.equal(forVote([begun], NOW)[0].outing_date, undefined)
})

test('the question names a day only when the plans agree on one', () => {
  const on = (outing_date) => plan('A', [dinner('A')], { outing_date })
  assert.equal(sharedDay([on('2026-12-26'), on(undefined), on('2026-12-26')]), '2026-12-26')
  assert.equal(sharedDay([on('2026-12-26'), on('2026-12-27')]), null)
  assert.equal(sharedDay([on(undefined), on(undefined)]), null)
})

// ── Messages ─────────────────────────────────────────────────────────────────

test('the message to the group asks, and says until when', () => {
  const url = 'https://site.test/v/abcd2345'
  assert.equal(
    inviteMessage('2026-12-26', new Date(2026, 11, 25, 11, 0), url, NOW),
    `Saturday: which one?\nTap the one you want before 11 am on Christmas Day: ${url}`,
  )
  assert.equal(
    inviteMessage(null, new Date(2026, 11, 24, 18, 0), url, NOW),
    `Which one?\nTap the one you want before 6 pm today: ${url}`,
  )
})

test('the result names the plan, without links from its title', () => {
  const url = 'https://site.test/q/wxyz6789'
  const quest = plan('Rooftop first www.spam.example', [stop('X', '17:28')])
  const over = vote({ closed: true, winner: 0, plans: [{ id: 'wxyz6789', quest }] })
  const message = resultMessage(over, url, NOW)
  assert.match(message, /^Saturday: it's Rooftop first.*, 5:30 pm\nThe whole plan: https:\/\/site\.test\/q\/wxyz6789$/)
  assert.doesNotMatch(message, /spam/)
  assert.match(resultMessage({ ...over, day: null }, url, NOW), /^It's Rooftop first/)
})
