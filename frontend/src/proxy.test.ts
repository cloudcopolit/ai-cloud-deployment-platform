import { NextRequest } from 'next/server'
import { describe, expect, it } from 'vitest'

import { proxy } from './proxy'

function request(path: string, token?: string) {
  const req = new NextRequest(new URL(path, 'http://localhost:3000'))
  if (token) req.cookies.set('access_token', token)
  return req
}

function redirectTarget(res: Response) {
  const location = res.headers.get('location')
  return location ? new URL(location) : null
}

describe('proxy route protection', () => {
  it.each(['/dashboard', '/projects/42', '/servers', '/account', '/team'])(
    'redirects anonymous visitors from %s to /login with a callback',
    (path) => {
      const res = proxy(request(path))

      expect(res.status).toBe(307)
      const target = redirectTarget(res)
      expect(target?.pathname).toBe('/login')
      expect(target?.searchParams.get('next')).toBe(path)
    }
  )

  it.each(['/', '/login', '/register', '/aws-icons/rds.svg'])('lets anonymous visitors open %s', (path) => {
    const res = proxy(request(path))

    expect(redirectTarget(res)).toBeNull()
    expect(res.headers.get('x-middleware-next')).toBe('1')
  })

  it('sends signed-in users away from /login to the dashboard', () => {
    const res = proxy(request('/login', 'token'))

    expect(res.status).toBe(307)
    expect(redirectTarget(res)?.pathname).toBe('/dashboard')
  })

  it('lets signed-in users open protected pages', () => {
    const res = proxy(request('/dashboard', 'token'))

    expect(redirectTarget(res)).toBeNull()
    expect(res.headers.get('x-middleware-next')).toBe('1')
  })

  it('keeps the whole address, and leads whoever is signed in there', () => {
    const wanted = '/projects/42/deployments/7?tab=plan'
    expect(redirectTarget(proxy(request(wanted)))?.searchParams.get('next')).toBe(wanted)
    const back = proxy(request(`/login?next=${encodeURIComponent(wanted)}`, 'token'))
    expect(back.headers.get('location')).toBe(`http://localhost:3000${wanted}`)
    const evil = proxy(request('/login?next=https://evil.example', 'token'))
    expect(redirectTarget(evil)?.pathname).toBe('/dashboard')
  })

  it('lets only scripts with the nonce of this answer run', () => {
    const [one, two] = [proxy(request('/')), proxy(request('/'))].map((res) => res.headers.get('content-security-policy') ?? '')
    const nonce = /'nonce-([^']+)'/
    expect(nonce.exec(one)?.[1]).toBeTruthy()
    expect(nonce.exec(one)?.[1]).not.toBe(nonce.exec(two)?.[1])
    const scripts = one.split('; ').find((rule) => rule.startsWith('script-src')) ?? ''
    expect(scripts).not.toContain('unsafe')
    expect(one).toContain("frame-ancestors 'none'")
  })
})
