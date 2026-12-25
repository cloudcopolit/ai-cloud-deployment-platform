'use client'

import { useEffect, useState } from 'react'

import { useDrawnAt } from '@/components/app/time'

/** The current time, read again every second while `active`. It begins with the moment the server drew
 *  the page, so that both write the same durations. */
export function useNow(active: boolean): number {
  const drawnAt = useDrawnAt()
  const [now, setNow] = useState(() => drawnAt ?? Date.now())
  useEffect(() => {
    if (!active) return
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [active])
  return now
}
