import { useCallback, useEffect, useState } from 'react'
import type { z } from 'zod'

import { apiFetch, inBackground } from '@/lib/api/client'
import type { ApiResult } from '@/lib/api/result'

/** For a part of a page that is read when somebody opens it, not with every visit of the page. */
export function useLoaded<T>(path: string, schema: z.ZodType<T>) {
  const [answer, setAnswer] = useState<ApiResult<T> | null>(null)

  useEffect(() => {
    const stop = new AbortController()
    void apiFetch(path, schema, { signal: stop.signal })
      .then(setAnswer)
      .catch(() => undefined)
    return () => stop.abort()
  }, [path, schema])

  /** Again, while something moves. What is shown stays when it does not work. */
  const refresh = useCallback(
    async (signal: AbortSignal) => {
      const next = await apiFetch(path, schema, { signal: inBackground(signal) })
      if (next.ok) setAnswer(next)
      return next.ok
    },
    [path, schema]
  )

  return { answer, set: (data: T) => setAnswer({ ok: true, data }), refresh }
}
