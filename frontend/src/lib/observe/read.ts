import { apiFetch } from '@/lib/api/client'
import type { ApiFailure, ApiResult } from '@/lib/api/result'
import { ReadingSchema, type Reading } from '@/lib/api/schemas'

const PAUSE_MS = 1000

const failed = (message: string): ApiFailure => ({ ok: false, kind: 'error', status: 0, code: 'NO_ANSWER', message })

function pause(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms)
    signal.addEventListener('abort', () => {
      clearTimeout(timer)
      resolve()
    })
  })
}

/** Waits until a server has answered. The API gives up on a server by itself, so this ends. Throws
 * only when it is cancelled. */
export async function waitFor<T extends { state: 'WAITING' | 'DONE' | 'FAILED'; message?: string | null }>(
  first: () => Promise<ApiResult<T>>,
  again: (last: T) => Promise<ApiResult<T>>,
  signal: AbortSignal
): Promise<ApiResult<T>> {
  let result = await first()
  while (result.ok && result.data.state === 'WAITING') {
    await pause(PAUSE_MS, signal)
    result = await again(result.data)
  }
  if (result.ok && result.data.state === 'FAILED') return failed(result.data.message ?? 'There was no answer.')
  return result
}

/** Asks an environment for its logs or metrics. */
export async function look(
  environmentId: string,
  what: 'logs' | 'metrics',
  ask: Record<string, unknown>,
  signal: AbortSignal
): Promise<ApiResult<Reading>> {
  return waitFor(
    () => apiFetch(`/environments/${environmentId}/${what}`, ReadingSchema, { method: 'POST', body: ask, signal }),
    (last) => apiFetch(`/readings/${last.id}`, ReadingSchema, { signal }),
    signal
  )
}
