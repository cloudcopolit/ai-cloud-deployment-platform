import { type NextRequest } from 'next/server'

/**
 * The console's API is not reachable from outside; the browser talks to it through here. Same
 * origin, so the session cookie never has to be allowed for another site.
 */
const API_URL = process.env.OPS_API_INTERNAL_URL ?? 'http://localhost:8001'
const PASSED_ON = ['cookie', 'origin', 'referer', 'content-type', 'user-agent', 'x-forwarded-for', 'x-background']
const PASSED_BACK = ['content-type', 'location', 'cache-control', 'x-request-id']

async function pass(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params
  const url = `${API_URL}/ops/v1/${path.map(encodeURIComponent).join('/')}${request.nextUrl.search}`
  const headers = new Headers({ accept: 'application/json' })
  for (const name of PASSED_ON) {
    const value = request.headers.get(name)
    if (value) headers.set(name, value)
  }
  const body = request.method === 'GET' ? undefined : await request.arrayBuffer()
  let answer: Response
  try {
    answer = await fetch(url, { method: request.method, headers, body, redirect: 'manual', cache: 'no-store' })
  } catch {
    return Response.json(
      { error: { code: 'BACKEND_UNREACHABLE', message: 'The API of the console cannot be reached.' } },
      { status: 502 }
    )
  }
  const back = new Headers()
  for (const name of PASSED_BACK) {
    const value = answer.headers.get(name)
    if (value) back.set(name, value)
  }
  for (const cookie of answer.headers.getSetCookie()) back.append('set-cookie', cookie)
  return new Response(answer.status === 204 ? null : answer.body, { status: answer.status, headers: back })
}

export { pass as GET, pass as POST, pass as PUT }
