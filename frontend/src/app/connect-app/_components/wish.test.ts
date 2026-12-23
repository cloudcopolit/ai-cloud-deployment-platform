import { describe, expect, it } from 'vitest'

import { readWish } from './wish'

describe('readWish', () => {
  it('takes what the API knows, and nothing else', () => {
    const wish = readWish('?client_id=cpc_1&scope=read+propose&state=a%2Bb&prompt=consent')
    expect(wish).toMatchObject({ client_id: 'cpc_1', scope: 'read propose', state: 'a+b', resource: '' })
    expect(Object.keys(wish ?? {})).toHaveLength(8)
  })
  it('says when nobody asked', () => {
    expect(readWish('')).toBeNull()
    expect(readWish('?scope=read')).toBeNull()
  })
})
