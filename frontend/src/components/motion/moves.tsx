'use client'

import { useEffect } from 'react'

import { useStill } from '@/lib/use-still'

/**
 * Brings the marked parts of a public page to life (ADR-104). Motion comes when the browser has
 * nothing better to do, so it costs the first look at the page nothing; whoever wants less motion does
 * not fetch it at all.
 */
export function Moves() {
  const still = useStill()
  useEffect(() => {
    if (still) return
    let stop: (() => void) | null = null
    let here = true
    const start = () =>
      void import('./follow').then(({ follow }) => {
        if (here) stop = follow(document)
      })
    const idle = 'requestIdleCallback' in window ? requestIdleCallback(start, { timeout: 1500 }) : null
    if (idle === null) start()
    return () => {
      here = false
      if (idle !== null) cancelIdleCallback(idle)
      stop?.()
    }
  }, [still])
  return null
}
