import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { Loader2, Moon } from 'lucide-react'

import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { HoursSchema, type Environment } from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import { useLoaded } from '@/lib/use-loaded'
import { usePoll } from '@/lib/use-poll'

const TITLE = { ON: 'It runs', OFF: 'It sleeps', STOPPING: 'It is being stopped', STARTING: 'It is starting' }

/** Outside of its working hours: since when, until when, and a way to start it now. */
export function Sleeping({ environment }: { environment: Environment }) {
  const router = useRouter()
  const path = `/environments/${environment.id}`
  const { answer, set } = useLoaded(`${path}/hours`, HoursSchema)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const hours = answer?.ok ? answer.data : null
  const power = hours?.power ?? environment.power
  const awake = hours?.should_run ?? false

  usePoll(
    async (signal) => {
      const now = await apiFetch(`${path}/hours`, HoursSchema, { signal })
      if (!now.ok) return { done: false, changed: false }
      set(now.data)
      if (now.data.power === 'ON') router.refresh()
      return { done: now.data.power === 'ON', changed: now.data.power !== power }
    },
    { enabled: power !== 'ON', intervalMs: 5000, maxMs: 20_000 }
  )

  async function start() {
    setBusy(true)
    const now = await apiFetch(`${path}/awake`, HoursSchema, { method: 'POST', body: { hours: 3 } })
    setBusy(false)
    setFailure(now.ok ? null : now)
    if (now.ok) set(now.data)
  }

  const Icon = power === 'STARTING' || power === 'STOPPING' ? Loader2 : Moon
  return (
    <div role="status" className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-xl border p-4">
      <Icon className={`size-5 shrink-0 text-muted-foreground ${Icon === Loader2 ? 'animate-spin' : ''}`} aria-hidden />
      <div className="min-w-0 flex-1 basis-64">
        <h2 className="font-medium">{TITLE[power]}</h2>
        <p className="max-w-prose text-sm text-muted-foreground">
          {power === 'STARTING' ? (
            'Its database comes first, which takes several minutes.'
          ) : hours?.next_change && !awake ? (
            <>
              Nobody can open it outside of its working hours. It starts again <Time at={hours.next_change} show="exact" />.
            </>
          ) : awake ? (
            'It starts in a moment.'
          ) : (
            'Nobody can open it outside of its working hours.'
          )}
          {hours?.error ? ` ${hours.error}` : ''}
        </p>
        {failure ? <ErrorState failure={failure} /> : null}
      </div>
      {power === 'OFF' && !awake && may(environment, 'deploy') ? (
        <Button variant="outline" disabled={busy} onClick={() => void start()}>
          {busy ? 'Starting…' : 'Start it for 3 hours'}
        </Button>
      ) : null}
    </div>
  )
}
