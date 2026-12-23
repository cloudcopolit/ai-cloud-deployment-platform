import { describe, expect, it } from 'vitest'

import { pageOfOurs } from './return-to'

describe('the way back after signing in', () => {
  it.each(['/dashboard', '/projects/1/deployments/2?tab=logs', '/team/1?tab=audit&action=A', '/signed-in'])('keeps %s', (path) =>
    expect(pageOfOurs(path)).toBe(path)
  )
  it.each([
    null,
    undefined,
    '',
    'dashboard',
    '//evil.example',
    '/\\evil.example',
    'https://evil.example/dashboard',
    '/dashboard@evil.example',
    '/dashboardx',
    '/login',
    'javascript:alert(1)',
    `/projects/${'a'.repeat(600)}`
  ])('does not follow %s', (path) => expect(pageOfOurs(path)).toBe('/dashboard'))
})
