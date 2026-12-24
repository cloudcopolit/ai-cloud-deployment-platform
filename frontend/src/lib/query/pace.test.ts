import { expect, test } from 'vitest'

import { makePace } from './pace'

const PACE = { every: 1000, slowest: 3000 }

test('asks slower while nothing changes, and soon again when something does', () => {
  const pace = makePace()
  const [same, news] = [{}, {}]
  expect(pace.next(PACE, { at: 1, data: same })).toBe(1000)
  expect(pace.next(PACE, { at: 2, data: same })).toBe(1500)
  expect(pace.next(PACE, { at: 2, data: same })).toBe(1500) // the same answer, looked at twice
  expect(pace.next(PACE, { at: 3, data: same })).toBe(2250)
  expect(pace.next(PACE, { at: 4, data: same })).toBe(3000)
  expect(pace.next(PACE, { at: 5, data: news })).toBe(1000)
})

test('a new pace counts at once', () => {
  const pace = makePace()
  const data = {}
  pace.next({ every: 1000, slowest: 30_000 }, { at: 1, data })
  for (let at = 2; at < 12; at++) pace.next({ every: 1000, slowest: 30_000 }, { at, data })
  expect(pace.next(PACE, { at: 11, data })).toBe(3000)
})
