'use client'

import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { z } from 'zod'

import { apiFetch, inBackground } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { makePace, NORMAL, type Pace } from './pace'

/** An answer of the API that is no data, thrown so that the store knows it as an error. */
class NoData extends Error {
  constructor(readonly failure: ApiFailure) {
    super(failure.message)
  }
}

export type Live<T> = {
  data: T | undefined
  /** why the newest question had no answer; what is shown stays */
  failure: ApiFailure | null
  /** after something was done: take the answer of that request */
  set: (data: T) => void
  /** ask now */
  refresh: () => Promise<void>
}

/**
 * Something of the API that may change while somebody looks (ADR-016, ADR-106). It asks soon while
 * things change and slower while nothing does, not at all in a hidden tab, and ends when `live` is
 * false. Such questions do not keep a session alive.
 */
export function useLive<T>({
  path,
  schema,
  initial,
  live,
  pace: { every, slowest } = NORMAL
}: {
  path: string
  schema: z.ZodType<T>
  /** what the server drew the page with */
  initial?: T
  live: boolean | ((data: T | undefined) => boolean)
  pace?: Partial<Pace>
}): Live<T> {
  const client = useQueryClient()
  const key = useMemo(() => [path], [path])
  const [pace] = useState(makePace)
  const { data, error, refetch } = useQuery<T, Error>({
    queryKey: key,
    queryFn: async ({ signal }) => {
      // the first look is somebody's; every later one is the page's own
      const again = client.getQueryData(key) !== undefined
      const answer = await apiFetch(path, schema, { signal: again ? inBackground(signal) : signal })
      if (!answer.ok) throw new NoData(answer)
      return answer.data
    },
    initialData: initial,
    // the server draws a page with newer answers than the ones left over from the last visit
    gcTime: 0,
    refetchInterval: ({ state }) => {
      if (!(typeof live === 'function' ? live(state.data) : live)) return false
      return pace.next(
        { every: every ?? NORMAL.every, slowest: slowest ?? Math.max(NORMAL.slowest, every ?? 0) },
        { at: Math.max(state.dataUpdatedAt, state.errorUpdatedAt), data: state.data }
      )
    },
    refetchIntervalInBackground: false,
    // whoever comes back to the tab sees at once what became of it
    refetchOnWindowFocus: ({ state }) => ((typeof live === 'function' ? live(state.data) : live) ? 'always' : false)
  })

  const drawn = useRef(initial)
  useEffect(() => {
    if (initial === undefined || drawn.current === initial) return
    drawn.current = initial
    client.setQueryData(key, initial)
  }, [client, initial, key])

  return {
    data,
    failure: error instanceof NoData ? error.failure : null,
    set: useCallback((next: T) => void client.setQueryData(key, next), [client, key]),
    refresh: useCallback(async () => void (await refetch()), [refetch])
  }
}
