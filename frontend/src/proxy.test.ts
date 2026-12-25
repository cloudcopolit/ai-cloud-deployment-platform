import { NextRequest } from 'next/server'
import { afterEach, describe, expect, it, vi } from 'vitest'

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

describe('proxy and the two languages', () => {
  const inArabic = (path: string, token?: string) => {
    const req = request(path, token)
    req.cookies.set('language', 'ar')
    return req
  }

  it('draws an Arabic address with the page behind it', () => {
    const res = proxy(request('/ar/prices?from=mail'))

    expect(new URL(res.headers.get('x-middleware-rewrite') ?? '').pathname).toBe('/prices')
    expect(res.headers.get('x-middleware-request-x-language')).toBe('ar')
    expect(res.headers.get('x-middleware-request-x-page')).toBe('/prices?from=mail')
    expect(res.cookies.get('language')?.value).toBe('ar')
    expect(res.headers.get('Content-Security-Policy')).toContain('nonce-')
  })

  it('says English for every other address, whatever the visitor sends', () => {
    const req = request('/prices')
    req.headers.set('x-language', 'ar')

    expect(proxy(req).headers.get('x-middleware-request-x-language')).toBe('en')
  })

  it.each(['/terms', '/projects/42', '/team/7'])('has one address for %s', (path) => {
    expect(redirectTarget(proxy(request(`/ar${path}`, 'token')))?.pathname).toBe(path)
  })

  it('signs in in the language somebody read last', () => {
    const target = redirectTarget(proxy(inArabic('/projects/42')))

    expect(target?.pathname).toBe('/ar/login')
    expect(target?.searchParams.get('next')).toBe('/projects/42')
    expect(redirectTarget(proxy(inArabic('/invite')))?.pathname).toBe('/ar/invite')
  })

  it('lets them change to English', () => {
    const res = proxy(inArabic('/login?language=en'))

    expect(redirectTarget(res)).toBeNull()
    expect(res.cookies.get('language')?.value).toBe('en')
  })

  it('opens the overview and a plan as somebody read last, and a public page as its address says', () => {
    const plan = '/projects/f41c117e-88f5-4c58-872c-3d664c4c4ad4/deployments/d8d43bb4-0511-4e87-9728-ad12d4bd232f'
    expect(redirectTarget(proxy(inArabic('/dashboard', 'token')))?.pathname).toBe('/ar/dashboard')
    expect(redirectTarget(proxy(inArabic(plan, 'token')))?.pathname).toBe(`/ar${plan}`)
    expect(redirectTarget(proxy(inArabic('/prices', 'token')))).toBeNull()
    expect(redirectTarget(proxy(inArabic('/dashboard?language=en', 'token')))).toBeNull()
    // without a session the Arabic address is as closed as the other
    expect(redirectTarget(proxy(request('/ar/dashboard')))?.pathname).toBe('/login')
  })

  it('does not change the language under a page that is open', () => {
    const part = inArabic('/dashboard', 'token')
    part.headers.set('sec-fetch-mode', 'cors')
    const res = proxy(part)
    expect(redirectTarget(res)).toBeNull()
    expect(res.cookies.get('language')).toBeUndefined()
  })

  it('sends signed-in users away from the Arabic sign-in too', () => {
    expect(redirectTarget(proxy(request('/ar/login', 'token')))?.pathname).toBe('/dashboard')
  })
})

describe('where the API is', () => {
  afterEach(() => vi.unstubAllEnvs())

  async function policyFor(api: string) {
    vi.stubEnv('NEXT_PUBLIC_API_URL', api)
    vi.resetModules()
    const { proxy: fresh } = await import('./proxy')
    return fresh(request('/login')).headers.get('Content-Security-Policy') ?? ''
  }

  it('names the address of an API that is somewhere else', async () => {
    expect(await policyFor('https://api.example.com/v1')).toContain("connect-src 'self' https://api.example.com;")
  })

  it('needs no name for an API behind the address of the site', async () => {
    const policy = await policyFor('/api')
    expect(policy).toContain("connect-src 'self';")
    expect(policy).toMatch(/form-action 'self'$/)
  })
})
