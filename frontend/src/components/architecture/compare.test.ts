import { describe, expect, it } from 'vitest'

import type { DesignOption } from '@/lib/api/schemas'
import { ranked, suits, weightsOf } from './compare'

function option(id: string, points: Partial<Record<'price' | 'availability' | 'data', number>>): DesignOption {
  const scores = Object.entries(points).map(([criterion, value]) => ({
    criterion: criterion as 'price',
    points: value,
    why: ''
  }))
  return { id, name: id, summary: '', monthly_usd: null, price_note: '', scores, suits: 0 }
}

const cheap = option('cheap', { price: 5, availability: 2, data: 1 })
const safe = option('safe', { price: 2, availability: 5, data: 5 })

describe('comparing the ways to run a design', () => {
  it('weighs points as the API does', () => {
    // (2*2 + 3*5 + 3*5) / (5 * 8) = 85 %
    expect(suits(safe, { price: 2, availability: 3, data: 3 })).toBe(85)
    expect(suits(safe, {})).toBe(0)
  })

  it('puts another one first when other things matter', () => {
    const order = (weights: object) => ranked([safe, cheap], weights).map((row) => row.option.id)
    expect(order({ price: 1, availability: 3, data: 3 })).toEqual(['safe', 'cheap'])
    expect(order({ price: 3 })).toEqual(['cheap', 'safe'])
    expect(order({})).toEqual(['safe', 'cheap'])
  })

  it('starts from the weights of the API', () => {
    expect(weightsOf([{ id: 'price', name: 'Price', weight: 2, why: '' }])).toEqual({ price: 2 })
  })
})
