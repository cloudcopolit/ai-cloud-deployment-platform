import 'server-only'

import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import { cache } from 'react'

import { OFFLINE, type ApiFailure } from '@/lib/api/result'
import type { components } from './openapi'

/** The console and its API are one release, so the generated types are the whole contract. */
export type Schemas = components['schemas']
export type Got<T> = { ok: true; data: T } | ApiFailure

const API_URL = process.env.OPS_API_INTERNAL_URL ?? 'http://localhost:8001'

/** GET in the name of the person who is signed in. Without a session: to the sign-in page. */
export async function get<T>(path: string): Promise<Got<T>> {
  const session = (await cookies()).get('ops_session')?.value
  let answer: Response
  try {
    answer = await fetch(`${API_URL}/ops/v1${path}`, {
      headers: { accept: 'application/json', cookie: `ops_session=${session ?? ''}` },
      cache: 'no-store'
    })
  } catch {
    return OFFLINE
  }
  if (answer.status === 401) redirect('/login')
  const body = await answer.json().catch(() => null)
  if (answer.ok) return { ok: true, data: body as T }
  return {
    ok: false,
    kind: answer.status === 403 ? 'forbidden' : answer.status === 404 ? 'not_found' : 'error',
    status: answer.status,
    code: body?.error?.code ?? `HTTP_${answer.status}`,
    message: body?.error?.message ?? `Request failed (${answer.status}).`
  }
}

/** Asked by the layout and by pages; the request is made once per page. */
export const getMe = cache(() => get<Schemas['Me']>('/me'))
