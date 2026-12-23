'use client'

import { useEffect, useRef, useState } from 'react'

import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { EnteredSchema } from '@/lib/api/schemas'
import { loadPage } from '@/lib/load-page'

/** The key stands behind the # and never reaches a server's log. It is taken off the address at once. */
export function Enter() {
  const key = useRef('')
  const [state, setState] = useState<'reading' | 'ready' | 'without' | 'busy'>('reading')
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  useEffect(() => {
    const id = setTimeout(() => {
      key.current ||= window.location.hash.slice(1)
      window.history.replaceState(null, '', window.location.pathname)
      setState(key.current ? 'ready' : 'without')
    })
    return () => clearTimeout(id)
  }, [])

  async function enter() {
    setState('busy')
    const answer = await apiFetch('/support/enter', EnteredSchema, { method: 'POST', body: { key: key.current } })
    key.current = ''
    if (answer.ok) return loadPage('/dashboard')
    setFailure(answer)
    setState('without')
  }

  return (
    <div className="space-y-4">
      <h1 className="font-brand text-4xl leading-none font-semibold">For CloudPilot’s support</h1>
      {failure ? <ErrorState failure={failure} /> : null}
      {state === 'without' ? (
        <p className="text-muted-foreground">
          This page opens only from the operations console, once and within a minute. Begin a visit there again.
        </p>
      ) : (
        <>
          <p className="text-muted-foreground">
            You will see the pages of a customer who allowed it, for half an hour at most, and you can change nothing. The
            customer sees who looked, when and why. It replaces your own sign-in in this browser.
          </p>
          <Button size="lg" onClick={() => void enter()} disabled={state !== 'ready'}>
            {state === 'busy' ? 'Opening…' : 'Look at the pages'}
          </Button>
        </>
      )}
    </div>
  )
}
