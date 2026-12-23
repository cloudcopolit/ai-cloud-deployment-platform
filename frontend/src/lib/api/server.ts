import { cookies } from 'next/headers'
import type { z } from 'zod'
import { OFFLINE, resultFromResponse, type ApiResult } from './result'

/* Server components call the API directly (http://backend:8000 inside Docker). */
const API_URL =
  process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000'

/** Somebody waits in front of an empty place; some answers need GitHub or AWS first. */
const PATIENCE_MS = 15_000

/** GET from the API for whoever is signed in; `key` is the cookie, sent as a bearer. */
export async function askApi<T>(
  path: string,
  schema: z.ZodType<T>,
  key?: string,
  patience = PATIENCE_MS
): Promise<ApiResult<T>> {
  try {
    const answer = await fetch(`${API_URL}${path}`, {
      headers: {
        Accept: 'application/json',
        ...(key ? { Authorization: `Bearer ${key}` } : {})
      },
      cache: 'no-store',
      signal: AbortSignal.timeout(patience)
    })
    return resultFromResponse(answer.status, await answer.json().catch(() => null), schema)
  } catch {
    return OFFLINE
  }
}

export async function apiGet<T>(path: string, schema: z.ZodType<T>): Promise<ApiResult<T>> {
  return askApi(path, schema, (await cookies()).get('access_token')?.value)
}
