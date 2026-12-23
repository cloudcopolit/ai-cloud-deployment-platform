import { describe, expect, it } from 'vitest'

import { stepsFrom, stepsText } from './prices'

describe('the share of AWS in one line', () => {
  it('reads what it writes', () => {
    const steps = [
      { percent: 10, up_to_usd: 1000 },
      { percent: 7.5, up_to_usd: 10000 },
      { percent: 5, up_to_usd: null }
    ]
    expect(stepsText(steps)).toBe('10% to 1000, 7.5% to 10000, 5%')
    expect(stepsFrom(stepsText(steps))).toEqual(steps)
    expect(stepsFrom('0')).toEqual([{ percent: 0, up_to_usd: null }])
  })

  it('refuses what has no end or two', () => {
    for (const wrong of ['', '10% to 1000', '5%, 4%', 'ten percent', '5%, 3% to 10, 2%']) expect(stepsFrom(wrong)).toBeNull()
  })
})
