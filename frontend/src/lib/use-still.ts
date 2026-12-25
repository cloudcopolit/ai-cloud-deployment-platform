'use client'

import { useSyncExternalStore } from 'react'

const QUERY = '(prefers-reduced-motion: reduce)'

function follow(changed: () => void) {
  const query = matchMedia(QUERY)
  query.addEventListener('change', changed)
  return () => query.removeEventListener('change', changed)
}

/** Whoever asked the device for less motion gets none: loops stop, and what would move is there at once. */
export const useStill = () =>
  useSyncExternalStore(
    follow,
    () => matchMedia(QUERY).matches,
    () => false
  )
