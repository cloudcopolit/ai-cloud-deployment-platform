import { NextResponse, type NextRequest } from 'next/server'

import { pageOfOurs } from '@/lib/return-to'

const PROTECTED = ['/dashboard', '/projects', '/agents', '/aws', '/servers', '/account', '/team']
const API = new URL(process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000').origin

/**
 * A script that somebody smuggles into a page would act as the customer, so only scripts with the
 * nonce of this answer run. Pictures of people come from GitHub and Google.
 */
function policy(nonce: string): string {
  const development = process.env.NODE_ENV === 'development'
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${development ? " 'unsafe-eval'" : ''}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: https://avatars.githubusercontent.com https://lh3.googleusercontent.com",
    `connect-src 'self' ${API}${development ? ' ws:' : ''}`,
    "font-src 'self'",
    "frame-ancestors 'none'",
    "object-src 'none'",
    "base-uri 'none'",
    `form-action 'self' ${API}`
  ].join('; ')
}

const isUnder = (path: string, area: string) => path === area || path.startsWith(`${area}/`)

export function proxy(request: NextRequest) {
  const { pathname, search, searchParams } = request.nextUrl
  const hasKey = request.cookies.has('access_token')

  if (!hasKey && PROTECTED.some((area) => isUnder(pathname, area))) {
    const signIn = new URL('/login', request.url)
    signIn.searchParams.set('next', pathname + search)
    return NextResponse.redirect(signIn)
  }
  if (hasKey && pathname === '/login') {
    return NextResponse.redirect(new URL(pageOfOurs(searchParams.get('next')), request.url))
  }

  const nonce = btoa(crypto.randomUUID())
  const headers = new Headers(request.headers)
  headers.set('x-nonce', nonce)
  headers.set('x-page', pathname + search)
  headers.set('Content-Security-Policy', policy(nonce))
  const response = NextResponse.next({ request: { headers } })
  response.headers.set('Content-Security-Policy', policy(nonce))
  return response
}

export const config = {
  // files are the same for everybody; everything else gets the policy
  matcher: [
    '/((?!_next/static|_next/image|favicon.ico|icon.svg|apple-icon.png|sitemap.xml|robots.txt|aws-icons/|icons/|logos/|\\.well-known).*)'
  ]
}
