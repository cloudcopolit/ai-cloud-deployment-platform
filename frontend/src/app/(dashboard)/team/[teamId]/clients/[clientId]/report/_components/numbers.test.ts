import { describe, expect, it } from 'vitest'

import { ENGLISH } from '@/lib/text/say'
import { minutes, monthNear } from './numbers'

describe('months of a report', () => {
  it.each([
    ['2026-12-01', -1, 'month', '2026-11'],
    ['2026-12-01', 1, 'month', '2027-01'],
    ['2026-01-01', -1, 'month', '2025-12'],
    ['2026-12-01', 0, 'last', '2026-12-31'],
    ['2028-02-01', 0, 'last', '2028-02-29']
  ] as const)('%s, %i: %s', (first, by, what, expected) => {
    expect(monthNear(first, by, what)).toBe(expected)
  })

  it('counts minutes in words', () => {
    expect([1, 31].map((n) => minutes(n, ENGLISH))).toEqual(['1 minute', '31 minutes'])
  })
})
