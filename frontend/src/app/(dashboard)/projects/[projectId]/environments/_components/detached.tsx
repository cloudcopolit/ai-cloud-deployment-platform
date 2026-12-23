'use client'

import { useState } from 'react'
import { useRouter } from 'next/navigation'

import { Disclosure } from '@/components/app/disclosure'
import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { AttachedSchema, type Detached } from '@/lib/api/schemas'

/** Environments that go on without CloudPilot, where their parts are, and the way back. */
export function DetachedEnvironments({ projectId, detached }: { projectId: string; detached: Detached[] }) {
  const router = useRouter()
  const [busy, setBusy] = useState<string | null>(null)
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  async function attach(id: string) {
    setBusy(id)
    setFailure(null)
    const answer = await apiFetch(`/environments/${id}/attach`, AttachedSchema, { method: 'POST', body: {} })
    if (answer.ok) {
      router.push(`/projects/${projectId}/environments/${id}`)
      return
    }
    setBusy(null)
    setFailure(answer)
  }

  return (
    <Section id="detached" title="Detached" aside="They run without CloudPilot.">
      <ul className="divide-y rounded-xl border">
        {detached.map((one) => (
          <li key={one.id} className="space-y-2 px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm">
                <span className="font-medium">{one.name}</span>{' '}
                <span className="text-muted-foreground">
                  detached <Time at={one.detached_at} />
                </span>
              </p>
              <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => void attach(one.id)}>
                {busy === one.id ? 'Attaching…' : `Attach ${one.name} again`}
              </Button>
            </div>
            <Disclosure title="Where its parts are">
              <ul className="list-disc space-y-1 ps-5 text-sm wrap-anywhere text-muted-foreground">
                {one.kept.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </Disclosure>
          </li>
        ))}
      </ul>
      {failure ? <ErrorState failure={failure} /> : null}
    </Section>
  )
}
