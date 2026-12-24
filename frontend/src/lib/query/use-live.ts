'use client'

import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { z } from 'zod'

import { apiFetch, inBackground } from '@/lib/api/client'
import type { ApiFailure, ApiResult } from '@/lib/api/result'
import { makePace, paceOf, type Pace } from './pace'

/** An answer of the API that is no data, thrown so that the store knows it as an error. */
class NoData extends Error {
  constructor(readonly failure: ApiFailure) {
    super(failure.message)
  }
}

type Question<T> = {
  /** `null`: there is nothing to ask about yet */
  path: string | null
  schema: z.ZodType<T>
  /** what is asked about, where the path alone does not say it */
  about?: string
  /** another way to ask than reading `path` */
  ask?: (signal: AbortSignal) => Promise<ApiResult<T>>
  /** what the server drew the page with */
  initial?: T
  /** whether it can still change. Without it the question is asked once */
  live?: boolean | ((data: T | undefined, failure: ApiFailure | null) => boolean)
  pace?: Partial<Pace> | ((data: T | undefined) => Partial<Pace>)
  /** show the answer to the last path until the one to this path is there */
  keep?: boolean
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

const failureOf = (error: Error | null) => (error instanceof NoData ? error.failure : null)

/**
 * Something of the API that may change while somebody looks (ADR-016, ADR-106). It asks soon while
 * things change and slower while nothing does, not at all in a hidden tab, and ends when `live` is
 * false. Such questions do not keep a session alive. Two parts of a page that ask the same question
 * share its answer.
 */
export function useLive<T>({ path, about, schema, ask, initial, live = false, pace, keep }: Question<T>): Live<T> {
  const client = useQueryClient()
  const key = useMemo(() => (about === undefined ? [path] : [path, about]), [path, about])
  const [waits] = useState(makePace)
  const goesOn = (data: T | undefined, error: Error | null) => (typeof live === 'function' ? live(data, failureOf(error)) : live)

  const { data, error, refetch } = useQuery<T, Error>({
    queryKey: key,
    enabled: path !== null,
    queryFn: async ({ signal }) => {
      // the first look is somebody's; every later one is the page's own
      const mine = client.getQueryData(key) === undefined ? signal : inBackground(signal)
      const answer = await (ask ? ask(mine) : apiFetch(path ?? '', schema, { signal: mine }))
      if (!answer.ok) throw new NoData(answer)
      return answer.data
    },
    initialData: initial,
    placeholderData: keep ? keepPreviousData : undefined,
    // what a visit leaves behind is older than what the server draws the next one with
    gcTime: 0,
    refetchInterval: ({ state }) =>
      goesOn(state.data, state.error) &&
      waits.next(paceOf(typeof pace === 'function' ? pace(state.data) : pace), {
        at: Math.max(state.dataUpdatedAt, state.errorUpdatedAt),
        data: state.data
      }),
    // whoever comes back to the tab sees at once what became of it
    refetchOnWindowFocus: ({ state }) => goesOn(state.data, state.error) && 'always'
  })

  // the server drew the page again (router.refresh)
  const drawn = useRef(initial)
  useEffect(() => {
    if (initial === undefined || drawn.current === initial) return
    drawn.current = initial
    client.setQueryData(key, initial)
  }, [client, initial, key])

  return {
    data,
    failure: failureOf(error),
    set: useCallback((next: T) => void client.setQueryData(key, next), [client, key]),
    refresh: useCallback(async () => void (await refetch()), [refetch])
  }
}
