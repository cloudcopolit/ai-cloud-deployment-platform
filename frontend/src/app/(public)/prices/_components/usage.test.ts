import { describe, expect, it } from 'vitest'

import { isWhole, queryOf, START } from './usage'

describe('usage', () => {
  it('asks the API with every number', () => {
    expect(queryOf(START)).toBe('projects=1&environments=2&aws_usd=100&servers=0')
  })
  it('waits while a field is empty or out of range', () => {
    expect(isWhole(START)).toBe(true)
    expect(isWhole({ ...START, aws_usd: 12.5 })).toBe(true)
    expect(isWhole({ ...START, projects: NaN })).toBe(false)
    expect(isWhole({ ...START, projects: 1.5 })).toBe(false)
    expect(isWhole({ ...START, environments: 21 })).toBe(false)
    expect(isWhole({ ...START, servers: -1 })).toBe(false)
  })
})
