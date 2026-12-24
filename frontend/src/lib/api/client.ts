'use client'

import type { z } from 'zod'

import { signInAgain } from '@/lib/session-gate'
import { OFFLINE, resultFromResponse, type ApiResult } from './result'

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000'
const PATIENCE_MS = 30_000

/** For a link the browser follows itself, such as a download. */
export const addressOf = (path: string) => `${API_URL}${path}`

type ApiInit = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  signal?: AbortSignal
  headers?: Record<string, string>
}

const quiet = new WeakSet<AbortSignal>()

/** Marks the requests of a page that refreshes itself: they do not keep a session alive. */
export function inBackground(signal: AbortSignal): AbortSignal {
  quiet.add(signal)
  return signal
}

export const isInBackground = (signal: AbortSignal) => quiet.has(signal)

async function send(path: string, { method = 'GET', body, signal, headers }: ApiInit): Promise<Response> {
  const patience = AbortSignal.timeout(PATIENCE_MS)
  return fetch(`${API_URL}${path}`, {
    method,
    credentials: 'include',
    cache: 'no-store',
    headers: {
      Accept: 'application/json',
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...(signal && quiet.has(signal) ? { 'X-Background': '1' } : {}),
      ...headers
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: signal ? AbortSignal.any([signal, patience]) : patience
  })
}

/**
 * Browser-side API call with the session's cookie. Never throws except on cancellation (so callers
 * can ignore aborted requests); every other outcome is an ApiResult. When the session has ended,
 * the page asks to sign in again and the same request is sent once more: nothing written is lost.
 */
export async function apiFetch<T>(path: string, schema: z.ZodType<T>, init: ApiInit = {}): Promise<ApiResult<T>> {
  try {
    let answer = await send(path, init)
    if (answer.status === 401 && (await signInAgain())) answer = await send(path, init)
    return resultFromResponse(answer.status, await answer.json().catch(() => null), schema)
  } catch (error) {
    if (init.signal?.aborted) throw error
    return OFFLINE
  }
}
