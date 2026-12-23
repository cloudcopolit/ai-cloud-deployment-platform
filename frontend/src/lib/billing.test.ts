import { describe, expect, it } from 'vitest'

import type { PlanOffer } from '@/lib/api/schemas'
import { dayName, formatMoney, isFree, monthName, planParts, shareInWords, shortMoney } from './billing'

const PRO: PlanOffer = {
  code: 'PRO',
  name: 'Pro',
  price_version_id: '1',
  currency: 'USD',
  current: false,
  limits: { production: true },
  prices: {
    project: 29,
    projects_at_least: 0,
    environments_included: 2,
    environment: 10,
    server: 15,
    aws_share: [
      { up_to_usd: 1000, percent: 10 },
      { up_to_usd: 10000, percent: 7 },
      { up_to_usd: null, percent: 5 }
    ],
    aws_share_limit: 300,
    ai_runs_included: 20,
    ai_run: 0.5
  }
}
const FREE: PlanOffer = {
  ...PRO,
  code: 'FREE',
  limits: { max_projects: 1, max_environments: 1, production: false },
  prices: { ...PRO.prices, project: 0, environment: 0, server: 0, aws_share: [], aws_share_limit: null, ai_runs_included: 5 }
}

describe('money', () => {
  it('is written as on the invoice', () => {
    expect(formatMoney(1234.5)).toBe('$1,234.50')
    expect(formatMoney(900, 'EGP')).toBe('EGP 900.00')
    expect(formatMoney(-12)).toBe('−$12.00')
    expect(shortMoney(29)).toBe('$29')
    expect(shortMoney(0.5)).toBe('$0.50')
  })

  it('says the share of AWS in one sentence', () => {
    expect(shareInWords(PRO.prices.aws_share)).toBe('10% of the first $1,000, 7% up to $10,000, 5% above')
    expect(shareInWords([{ up_to_usd: null, percent: 5 }])).toBe('5%')
  })
})

describe('plans', () => {
  it('name what they cost and hold', () => {
    expect(planParts(PRO).map((part) => part.text)).toEqual([
      '$29 for each that runs',
      'Production and 1 more in each project, each one more $10',
      '10% of the first $1,000, 7% up to $10,000, 5% above of what your applications cost there, never more than $300 for one environment',
      '$15 for each',
      '20 a month for each project'
    ])
    expect(planParts(FREE).map((part) => part.text)).toEqual([
      '1 project',
      '1 environment, no production',
      'No share',
      'Included',
      '5 a month'
    ])
    expect(planParts({ ...PRO, prices: { ...PRO.prices, projects_at_least: 10 } })[0].text).toBe(
      '$29 for each that runs, at least 10'
    )
    expect([isFree(FREE), isFree(PRO)]).toEqual([true, false])
  })
})

describe('days', () => {
  it('are the same everywhere in the world', () => {
    expect(monthName('2027-03-01')).toBe('March 2027')
    expect(dayName('2027-04-17T23:30:00Z')).toBe('17 April 2027')
  })
})
