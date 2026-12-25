import { expect, test } from 'vitest'

import { monthsAsBars, stackOf, sumOf } from './stack'

const BARS = [
  { id: 'nov', label: 'Nov' },
  { id: 'dec', label: 'Dec' }
]
const at = (bar: string, id: string, value: number) => ({ bar, id, name: id.toUpperCase(), value })

test('each month has its parts, and a month without any stays', () => {
  const { bars, groups } = stackOf(BARS, [at('dec', 'a', 2), at('dec', 'a', 3), at('dec', 'b', 1)], 'Others')
  expect(bars).toEqual([
    { id: 'nov', label: 'Nov', parts: {} },
    { id: 'dec', label: 'Dec', parts: { a: 5, b: 1 } }
  ])
  expect(groups.map(({ name }) => name)).toEqual(['A', 'B'])
  expect(sumOf(bars[1]!)).toBe(6)
})

test('the colour of a thing does not follow its size', () => {
  const colors = (amounts: ReturnType<typeof at>[]) =>
    Object.fromEntries(stackOf(BARS, amounts, 'Others').groups.map(({ id, color }) => [id, color]))
  expect(colors([at('nov', 'a', 1), at('nov', 'b', 9)])).toEqual(colors([at('nov', 'a', 9), at('nov', 'b', 1)]))
})

test('what is small goes together, and nothing is lost', () => {
  const amounts = ['a', 'b', 'c', 'd', 'e', 'f'].map((id, i) => at('dec', id, i + 1))
  const { bars, groups } = stackOf(BARS, amounts, 'Others')
  expect(groups.map(({ name }) => name)).toEqual(['C', 'D', 'E', 'F', 'Others'])
  expect(bars[1]!.parts.rest).toBe(3)
  expect(sumOf(bars[1]!)).toBe(21)
})

test('the month that goes on says so where there is room', () => {
  expect(monthsAsBars([{ first: '2026-11-01' }, { first: '2026-12-01' }])).toEqual([
    { id: '2026-11-01', label: 'Nov', full: 'November 2026' },
    { id: '2026-12-01', label: 'Dec', full: 'December 2026, until now' }
  ])
})
