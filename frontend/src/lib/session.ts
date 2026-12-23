import { cookies, headers } from 'next/headers'
import { redirect } from 'next/navigation'
import { cache } from 'react'

import type { ApiFailure } from '@/lib/api/result'
import { TeamSchema } from '@/lib/api/schemas'
import { apiGet, askApi } from '@/lib/api/server'
import { UserSchema, type User } from '@/lib/validations/auth'

type SignedIn =
  | { state: 'in'; user: User }
  | { state: 'out' }
  /** the API did not say: this is no reason to sign anybody out */
  | { state: 'unknown'; failure: ApiFailure }

/** Who opened this page. One request answers the layout and the page. */
export const whoIsThis = cache(async (): Promise<SignedIn> => {
  const key = (await cookies()).get('access_token')?.value
  if (!key) return { state: 'out' }
  const answer = await askApi('/auth/me', UserSchema, key, 5_000)
  if (answer.ok) return { state: 'in', user: answer.data }
  return answer.status === 401 ? { state: 'out' } : { state: 'unknown', failure: answer }
})

/** For pages behind the sign-in: leads there, and back to this page afterwards. */
export async function signedIn(): Promise<Exclude<SignedIn, { state: 'out' }>> {
  const who = await whoIsThis()
  if (who.state !== 'out') return who
  const here = (await headers()).get('x-page') ?? ''
  redirect(`/session/ended?next=${encodeURIComponent(here)}`)
}

/** The teams of whoever is signed in. The layout and the pages ask; one request answers all. */
export const getTeams = cache(() => apiGet('/teams', TeamSchema.array()))
