'use client'

import { useRouter } from 'next/navigation'
import { useEffect } from 'react'

/** Somebody leaves this page open during an incident. */
export function KeepFresh() {
  const router = useRouter()
  useEffect(() => {
    const id = setInterval(() => {
      if (!document.hidden) router.refresh()
    }, 30_000)
    return () => clearInterval(id)
  }, [router])
  return null
}
