'use client'

import { useState } from 'react'
import { loadPage } from '@/lib/load-page'

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000'

/** For the two sign-ins of development. A full load follows: nothing of before stays in the page. */
export function useSignIn(next: string) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()

  async function signIn(path: string, body: Record<string, unknown>) {
    setBusy(true)
    setError(undefined)
    try {
      const answer = await fetch(`${API_URL}${path}`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      })
      if (answer.ok) return loadPage(next)
      setError(
        answer.status === 404
          ? 'This sign-in is off on the backend, or the example data is missing.'
          : `Signing in did not work (HTTP ${answer.status}).`
      )
    } catch {
      setError('The CloudPilot API does not answer.')
    }
    setBusy(false)
  }

  return { busy, error, signIn }
}
