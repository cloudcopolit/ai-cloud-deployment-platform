'use client'

import { useState } from 'react'

import { Option } from '@/components/app/field'
import { GitLabMark } from '@/components/brand/logo'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import { ConnectAddressSchema } from '@/lib/api/schemas'

/** Sends the browser to GitLab, which asks the person, and brings them back to where they were. */
export function ConnectGitLab({
  teamId,
  projectId,
  writes: before = false,
  label = 'Connect GitLab'
}: {
  teamId: string
  projectId?: string
  writes?: boolean
  label?: string
}) {
  const [writes, setWrites] = useState(before)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()

  async function go() {
    setBusy(true)
    setError(undefined)
    const answer = await apiFetch(`/teams/${teamId}/gitlab`, ConnectAddressSchema, {
      method: 'POST',
      body: { writes, project_id: projectId ?? null }
    })
    if (answer.ok) return window.location.assign(answer.data.url)
    setBusy(false)
    setError(answer.message)
  }

  return (
    <div className="space-y-3">
      <Option
        title="Also show deployments at GitLab, and hear of every push at once"
        text="GitLab has no small right for this: it gives CloudPilot everything your account may do. Without it CloudPilot can only read, and looks for new commits every five minutes."
        checked={writes}
        disabled={busy}
        onChange={setWrites}
      />
      <Button type="button" variant="outline" onClick={() => void go()} disabled={busy}>
        <GitLabMark className="size-4" />
        {busy ? 'Opening GitLab…' : label}
      </Button>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  )
}
