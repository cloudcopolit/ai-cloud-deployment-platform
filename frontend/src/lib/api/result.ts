import { z } from 'zod'
import { ErrorEnvelopeSchema } from './schemas'

/** Outcome of an API call. Pages render every failure kind explicitly. */
export type ApiResult<T> =
  | { ok: true; data: T }
  | {
      ok: false
      kind: 'offline' | 'unauthenticated' | 'forbidden' | 'not_found' | 'refused' | 'invalid' | 'error'
      status: number
      code: string
      message: string
      /** machine-readable reasons, when the API gives several at once */
      details?: { code?: string; setting?: string; message: string }[]
    }

export type ApiFailure = Extract<ApiResult<never>, { ok: false }>

const DetailsSchema = z.array(z.object({ code: z.string().optional(), setting: z.string().optional(), message: z.string() }))

function kindFor(status: number): ApiFailure['kind'] {
  if (status === 401) return 'unauthenticated'
  if (status === 403) return 'forbidden'
  if (status === 404) return 'not_found'
  if (status === 400 || status === 409 || status === 422) return 'refused'
  return 'error'
}

/**
 * Turn an HTTP status and an already-parsed body into an ApiResult.
 * Error bodies are read through the API error envelope; success bodies are validated with `schema`.
 */
export function resultFromResponse<T>(status: number, body: unknown, schema: z.ZodType<T>): ApiResult<T> {
  if (status < 200 || status >= 300) {
    const envelope = ErrorEnvelopeSchema.safeParse(body)
    const details = DetailsSchema.safeParse(envelope.data?.error.details)
    return {
      ok: false,
      kind: kindFor(status),
      status,
      code: envelope.success ? envelope.data.error.code : `HTTP_${status}`,
      message: envelope.success ? envelope.data.error.message : `Request failed (${status}).`,
      ...(details.success && details.data.length ? { details: details.data } : {})
    }
  }
  const parsed = schema.safeParse(status === 204 ? null : body)
  if (!parsed.success) {
    const first = parsed.error.issues[0]
    const path = first ? `${first.path.join('.')}: ${first.message}` : 'unknown'
    if (typeof console !== 'undefined') {
      console.error('UNEXPECTED_RESPONSE schema mismatch:', parsed.error.issues, body)
    }
    return {
      ok: false,
      kind: 'invalid',
      status,
      code: 'UNEXPECTED_RESPONSE',
      message: `The server answered in an unexpected format (${path}).`
    }
  }
  return { ok: true, data: parsed.data }
}

/** What came, or null when it failed. Some answers are empty because there is nothing more to say
 *  (204): those are no failure, and come as an empty object. */
export function dataOf<T>(answer: ApiResult<T>): T | null {
  return answer.ok ? (answer.data ?? ({} as T)) : null
}

export const OFFLINE: ApiFailure = {
  ok: false,
  kind: 'offline',
  status: 0,
  code: 'BACKEND_UNREACHABLE',
  message: 'CloudPilot cannot be reached right now. Your applications go on running without it. Try again in a moment.'
}
