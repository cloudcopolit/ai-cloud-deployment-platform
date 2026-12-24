import { describe, expect, it } from 'vitest'

import { looksLikeRepository, pageOfLine } from './hosts'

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

describe('the page of a line of code', () => {
  const at = { sha: 'abc123', file: 'src/my app/main.py', line: 12 }
  it('is where each host has it', () => {
    expect(pageOfLine({ host: 'GITHUB', url: 'https://github.com/acme/shop' }, at)).toBe(
      'https://github.com/acme/shop/blob/abc123/src/my%20app/main.py#L12'
    )
    expect(pageOfLine({ host: 'GITLAB', url: 'https://gitlab.com/acme/shop/' }, { ...at, line: null })).toBe(
      'https://gitlab.com/acme/shop/-/blob/abc123/src/my%20app/main.py'
    )
  })
  it('is nowhere without an address of the web', () => {
    expect(pageOfLine({ host: 'GITHUB', url: 'javascript:alert(1)' }, at)).toBeNull()
  })
})
