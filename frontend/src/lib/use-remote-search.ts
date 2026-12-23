'use client'

import { useEffect, useRef, useState } from 'react'

export type RemoteSearch<T> = {
  query: string
  /** idle: too short to ask · asking: waiting for the server · done · failed */
  state: 'idle' | 'asking' | 'done' | 'failed'
  results: T[]
}

/**
 * Asks the server while somebody types: after a short pause, and only the last question counts.
 * An older answer can never replace a newer one, because its request is cancelled.
 */
export function useRemoteSearch<T>(
  ask: (query: string, signal: AbortSignal) => Promise<T[]>,
  { pauseMs = 250, from = 2 }: { pauseMs?: number; from?: number } = {}
) {
  const [search, setSearch] = useState<RemoteSearch<T>>({ query: '', state: 'idle', results: [] })
  const running = useRef<AbortController | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  useEffect(
    () => () => {
      clearTimeout(timer.current)
      running.current?.abort()
    },
    []
  )

  function change(query: string) {
    clearTimeout(timer.current)
    running.current?.abort()
    if (query.trim().length < from) return setSearch({ query, state: 'idle', results: [] })
    // earlier results stay visible while the next ones are fetched
    setSearch((before) => ({ ...before, query, state: 'asking' }))
    const own = new AbortController()
    running.current = own
    timer.current = setTimeout(() => {
      ask(query.trim(), own.signal).then(
        (results) => own.signal.aborted || setSearch({ query, state: 'done', results }),
        () => own.signal.aborted || setSearch({ query, state: 'failed', results: [] })
      )
    }, pauseMs)
  }

  return { ...search, change, again: () => change(search.query) }
}
