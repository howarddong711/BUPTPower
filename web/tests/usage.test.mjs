import { test } from 'node:test'
import assert from 'node:assert/strict'
import { daily, estimate, dayStart, fmt } from '../src/core.ts'
const midnight = Date.parse('2025-12-12T00:00:00+08:00') / 1000
const reading = (hours, remaining) => ({ observed: midnight + hours * 3600, remaining })
test('Beijing time, midnight split, no synthetic consumption on top-up', () => {
  assert.equal(dayStart(midnight + 100), midnight)
  assert.equal(fmt(midnight, 'full'), '2025-12-12 00:00')
  const result = daily([reading(-2, 9), reading(2, 7), reading(3, 100)], midnight + 10800, 3)
  assert.deepEqual(
    result.map((x) => x.usage),
    [null, 1, 1],
  )
  assert.equal(result[2].balance, 100)
  assert.equal(estimate(result, 100, false).left, null)
})
test('ignore an offline data gap and suppress stale forecasts', () => {
  const few = daily([reading(-40, 50), reading(1, 25)], midnight + 3600)
  assert.ok(few.every((d) => d.usage === null))
  const many = daily([reading(-72, 19), reading(-48, 16), reading(-24, 13), reading(0, 10)], midnight)
  assert.equal(estimate(many, 10, false).average, 3)
  assert.equal(estimate(many, 10, true).left, null)
  assert.equal(estimate(many, 10, false).left, 10 / 3)
})
