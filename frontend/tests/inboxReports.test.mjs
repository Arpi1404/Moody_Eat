// What the inbox does to its reports after a take-down or a delete. Run with
// `npm test`.

import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { reportsAfterTakeDown, withoutEntry, withoutReport } =
  await loadSource('lib/inboxView.ts')

const report = (reportId, kind, target, extra = {}) => ({
  reportId,
  kind,
  target,
  reason: 'spam',
  message: '',
  createdAt: '2026-12-20T10:00:00',
  takenDownAt: null,
  targetExists: true,
  ...extra,
})

const NOW = '2026-12-21T09:00:00.000Z'

test('a take-down marks that report, and the others about the same thing as gone', () => {
  const reports = [
    report('a', 'quest', 'abc'),
    report('b', 'quest', 'abc'),
    report('c', 'page', 'abc'),
    report('d', 'quest', 'xyz'),
  ]
  const [a, b, c, d] = reportsAfterTakeDown(reports, 'a', NOW)
  assert.equal(a.takenDownAt, NOW)
  assert.equal(a.targetExists, false)
  assert.equal(b.takenDownAt, null)
  assert.equal(b.targetExists, false)
  assert.equal(c.targetExists, true)
  assert.equal(d.targetExists, true)
})

test('a take-down keeps the time a report already has', () => {
  const reports = [report('a', 'page', 'p', { takenDownAt: 'earlier' })]
  assert.equal(reportsAfterTakeDown(reports, 'a', NOW)[0].takenDownAt, 'earlier')
})

test('an unknown report changes nothing', () => {
  const reports = [report('a', 'quest', 'abc')]
  assert.equal(reportsAfterTakeDown(reports, 'zzz', NOW), reports)
})

test('updaters applied to the current inbox cannot bring back a deleted entry', () => {
  let inbox = {
    entries: [{ feedbackId: 'e1' }, { feedbackId: 'e2' }],
    reports: [report('a', 'quest', 'abc'), report('b', 'page', 'p')],
  }
  // Two requests started from the same inbox, finishing one after the other.
  const deleteEntryUpdate = (cur) => ({ ...cur, entries: withoutEntry(cur.entries, 'e1') })
  const deleteReportUpdate = (cur) => ({ ...cur, reports: withoutReport(cur.reports, 'a') })
  inbox = deleteEntryUpdate(inbox)
  inbox = deleteReportUpdate(inbox)
  assert.deepEqual(inbox.entries.map((e) => e.feedbackId), ['e2'])
  assert.deepEqual(inbox.reports.map((r) => r.reportId), ['b'])
})
