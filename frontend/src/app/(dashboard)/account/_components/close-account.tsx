'use client'

import { useId, useState } from 'react'
import { z } from 'zod'

import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'

const WORDS = 'close my account'

/** Cannot be taken back, so it asks for words and not for a click. */
export function CloseAccount() {
  const id = useId()
  const [typed, setTyped] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  async function close(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    setFailure(null)
    const result = await apiFetch('/auth/me', z.null(), { method: 'DELETE' })
    if (result.ok) {
      // a full load: nothing of the closed account stays in the page
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign('/')
      return
    }
    setBusy(false)
    setFailure(result)
  }

  return (
    <form onSubmit={close} className="space-y-3">
      <div className="max-w-sm space-y-1.5">
        <Label htmlFor={id}>
          Type <span className="font-mono">{WORDS}</span> to confirm
        </Label>
        <Input id={id} value={typed} onChange={(event) => setTyped(event.target.value)} autoComplete="off" />
      </div>
      {failure ? <ErrorState failure={failure} /> : null}
      <Button type="submit" variant="destructive" disabled={busy || typed.trim().toLowerCase() !== WORDS}>
        {busy ? 'Closing…' : 'Close my account'}
      </Button>
    </form>
  )
}
