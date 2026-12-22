// When the site wears its seasonal look. Run with `npm test`.

import assert from 'node:assert/strict'
import test from 'node:test'
import { loadSource } from './loadSource.mjs'

const { resolveSeason, resolveTone } = await loadSource('lib/season.ts')

const config = { name: 'christmas', tone: 'berry', firstDay: '2026-12-01', lastDay: '2027-01-01' }
const on = (today, extra = {}) => resolveSeason({ today, config, ...extra })

test('on inside the dates, both ends included', () => {
  assert.equal(on('2026-12-22'), 'christmas')
  assert.equal(on('2026-12-01'), 'christmas')
  assert.equal(on('2027-01-01'), 'christmas')
})

test('off the day before and the day after', () => {
  assert.equal(on('2026-11-30'), null)
  assert.equal(on('2027-01-02'), null)
})

test('carries over the new year', () => {
  assert.equal(on('2026-12-31'), 'christmas')
  assert.equal(on('2027-01-01'), 'christmas')
  assert.equal(on('2027-01-02'), null)
})

test('a switch set to null is off', () => {
  assert.equal(on('2026-12-22', { config: null }), null)
})

test('the build setting beats the dates', () => {
  assert.equal(on('2027-06-01', { envValue: 'christmas' }), 'christmas')
  assert.equal(on('2027-06-01', { envValue: 'christmas', config: null }), 'christmas')
  assert.equal(on('2026-12-22', { envValue: 'off' }), null)
})

test('an unknown build setting is ignored', () => {
  for (const envValue of ['', 'xmas', 'true']) {
    assert.equal(on('2026-12-22', { envValue }), 'christmas')
    assert.equal(on('2027-06-01', { envValue }), null)
  }
})

test('the address beats the build setting both ways', () => {
  assert.equal(on('2026-12-22', { envValue: 'off', preview: 'christmas' }), 'christmas')
  assert.equal(on('2026-12-22', { envValue: 'christmas', preview: 'off' }), null)
  assert.equal(on('2026-12-22', { preview: 'default' }), 'christmas')
})

test('a tone asked for in the address wins', () => {
  for (const preview of ['pine', 'berry', 'cocoa']) {
    assert.equal(resolveTone({ preview, config }), preview)
  }
})

test('an unknown tone in the address is ignored', () => {
  for (const preview of ['', 'default', 'gold', null, undefined]) {
    assert.equal(resolveTone({ preview, config }), 'berry')
  }
})

test('with no switch set the tone is pine', () => {
  assert.equal(resolveTone({ config: null }), 'pine')
  assert.equal(resolveTone({ preview: 'cocoa', config: null }), 'cocoa')
})
