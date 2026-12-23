import { NextResponse, type NextRequest } from 'next/server'

import { askApi } from '@/lib/api/server'
import { pageOfOurs } from '@/lib/return-to'
import { UserSchema } from '@/lib/validations/auth'

/**
 * Leads to the sign-in and back. The cookie is only cleared when the API says that it is worth
 * nothing any more, so a link from another site to this address signs nobody out.
 */
export async function GET(request: NextRequest): Promise<NextResponse> {
  const next = pageOfOurs(request.nextUrl.searchParams.get('next'))
  const key = request.cookies.get('access_token')?.value
  const who = key ? await askApi('/auth/me', UserSchema, key) : null
  // signed in after all, or nobody can tell: the page itself shows which
  if (who && (who.ok || who.status !== 401)) return go(request, next)

  const signIn = go(request, `/login?next=${encodeURIComponent(next)}`)
  if (key) signIn.cookies.set('access_token', '', { path: '/', maxAge: 0 })
  return signIn
}

/** A relative address: behind a proxy the server does not know its own name. */
function go(_: NextRequest, to: string): NextResponse {
  return new NextResponse(null, {
    status: 307,
    headers: { Location: to, 'Cache-Control': 'no-store' }
  })
}
