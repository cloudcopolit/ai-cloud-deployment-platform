'use client'

import { z } from 'zod'

import { isInBackground } from '@/lib/api/client'
import { OFFLINE, resultFromResponse, type ApiResult } from '@/lib/api/result'
import { useLive } from '@/lib/query/use-live'

async function look<T>(path: string, signal: AbortSignal): Promise<ApiResult<T>> {
  try {
    const answer = await fetch(`/api${path}`, {
      cache: 'no-store',
      headers: isInBackground(signal) ? { 'x-background': '1' } : {},
      signal
    })
    // the types are generated from the API of the same release, so nothing is checked twice
    return resultFromResponse(answer.status, await answer.json().catch(() => null), z.custom<T>())
  } catch (error) {
    if (signal.aborted) throw error
    return OFFLINE
  }
}

/** Something of the console that changes while somebody looks. It does not keep a session alive, and
 *  ends with it: the page stays as it is, with whatever somebody was writing. */
export function useNow<T>(path: string, initial: T) {
  const { data = initial, failure } = useLive<T>({
    path,
    schema: z.custom<T>(),
    initial,
    ask: (signal) => look<T>(path, signal),
    live: (_, no) => no?.kind !== 'unauthenticated',
    pace: { every: 10_000, slowest: 30_000 }
  })
  return { now: data, failure }
}
