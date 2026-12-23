import { describe, expect, it } from 'vitest'

import { looksLikeRepository } from './hosts'

describe('the address of a repository', () => {
  it.each([
    'acme/shop',
    'https://github.com/acme/shop',
    'https://github.com/acme/shop.git',
    'https://github.com/acme/shop/',
    'git@github.com:acme/shop.git',
    'https://gitlab.com/acme/shop/backend/api',
    'https://gitlab.com/acme/shop/-/tree/main',
    'git@gitlab.com:acme/tools/api.git',
    'http://gitlab.localhost:8181/acme/shop'
  ])('%s', (address) => expect(looksLikeRepository(address)).toBe(true))

  it.each(['', 'shop', 'https://github.com/acme', 'acme/shop/api', 'javascript:alert(1)', 'https://github.com/a b/c'])(
    'not %s',
    (address) => expect(looksLikeRepository(address)).toBe(false)
  )
})
