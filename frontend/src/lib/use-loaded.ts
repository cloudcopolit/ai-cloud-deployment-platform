import type { z } from 'zod'

import type { ApiResult } from '@/lib/api/result'
import { useLive } from '@/lib/query/use-live'

/** For a part of a page that is read when somebody opens it, not with every visit of the page. */
export function useLoaded<T>(
  path: string,
  schema: z.ZodType<T>,
  options: Omit<Parameters<typeof useLive<T>>[0], 'path' | 'schema'> = {}
) {
  const { data, failure, set, refresh } = useLive({ path, schema, ...options })
  const answer: ApiResult<T> | null = data === undefined ? failure : { ok: true, data }
  return { answer, set, refresh }
}
