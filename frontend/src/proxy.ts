import { NextResponse, type NextRequest } from 'next/server'

import { pageOfOurs } from '@/lib/return-to'
import {
  asLanguage,
  hasArabic,
  inLanguage,
  LANGUAGE_COOKIE,
  opensAsLastRead,
  readAddress,
  type Language
} from '@/lib/text/language'

const PROTECTED = ['/dashboard', '/projects', '/agents', '/aws', '/servers', '/account', '/team']
const API = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000'
/** For the policy: the API's own address. Behind the address of the site ("/api") it needs none. */
const OTHER_ORIGIN = API.startsWith('/') ? '' : ` ${new URL(API).origin}`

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
    `connect-src 'self'${OTHER_ORIGIN}${development ? ' ws:' : ''}`,
    "font-src 'self'",
    "frame-ancestors 'none'",
    "object-src 'none'",
    "base-uri 'none'",
    `form-action 'self'${OTHER_ORIGIN}`
  ].join('; ')
}

const isUnder = (path: string, area: string) => path === area || path.startsWith(`${area}/`)

function remember(response: NextResponse, request: NextRequest, language: Language): NextResponse {
  if (asLanguage(request.cookies.get(LANGUAGE_COOKIE)?.value) !== language)
    response.cookies.set(LANGUAGE_COOKIE, language, { path: '/', maxAge: 31_536_000, sameSite: 'lax' })
  return response
}

export function proxy(request: NextRequest) {
  const { pathname, search, searchParams } = request.nextUrl
  const { language, path } = readAddress(pathname)
  const last = asLanguage(request.cookies.get(LANGUAGE_COOKIE)?.value)
  const hasKey = request.cookies.has('access_token')
  // a part of a page that is already open keeps the language of its frame
  const opens = (request.headers.get('sec-fetch-mode') ?? 'navigate') === 'navigate'

  // a page without Arabic has one address
  if (language === 'ar' && !hasArabic(path)) return NextResponse.redirect(new URL(path + search, request.url))
  if (!hasKey && PROTECTED.some((area) => isUnder(path, area))) {
    const signIn = new URL(inLanguage(last, '/login'), request.url)
    signIn.searchParams.set('next', path + search)
    return NextResponse.redirect(signIn)
  }
  if (hasKey && path === '/login') {
    return NextResponse.redirect(new URL(pageOfOurs(searchParams.get('next')), request.url))
  }
  if (opens && language === 'en' && last === 'ar' && opensAsLastRead(path) && searchParams.get('language') !== 'en') {
    return NextResponse.redirect(new URL(inLanguage('ar', path + search), request.url))
  }

  const nonce = btoa(crypto.randomUUID())
  const headers = new Headers(request.headers)
  headers.set('x-nonce', nonce)
  headers.set('x-page', path + search)
  headers.set('x-language', language)
  headers.set('Content-Security-Policy', policy(nonce))
  const response =
    language === 'ar'
      ? NextResponse.rewrite(new URL(path + search, request.url), { request: { headers } })
      : NextResponse.next({ request: { headers } })
  response.headers.set('Content-Security-Policy', policy(nonce))
  return opens && hasArabic(path) ? remember(response, request, language) : response
}

export const config = {
  // files are the same for everybody; everything else gets the policy
  matcher: [
    '/((?!_next/static|_next/image|favicon.ico|icon.svg|apple-icon.png|sitemap.xml|robots.txt|aws-icons/|icons/|logos/|\\.well-known).*)'
  ]
}
