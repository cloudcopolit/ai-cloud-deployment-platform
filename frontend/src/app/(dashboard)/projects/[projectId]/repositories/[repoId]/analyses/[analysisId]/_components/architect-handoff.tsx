'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'

import { AgentAvatar } from '@/components/agents/agent-avatar'
import { Disclosure } from '@/components/app/disclosure'
import { Field, NumberField } from '@/components/app/field'
import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import { AGENTS } from '@/lib/agents'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { ArchitectureVersionSchema } from '@/lib/api/schemas'
import { REGIONS } from '@/lib/regions'

const between = (value: number, least: number, most: number, otherwise: number) =>
  Number.isFinite(value) ? Math.min(most, Math.max(least, value)) : otherwise

/** After the analysis: a few numbers about the use, and the Architect agent makes a design. */
export function ArchitectHandoff({
  analysisId,
  projectId,
  existingHref,
  home,
  allowBlocked = false
}: {
  analysisId: string
  projectId: string
  existingHref: string | null
  /** where the team's applications run already */
  home: string
  allowBlocked?: boolean
}) {
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [users, setUsers] = useState(10_000)
  const [peak, setPeak] = useState(3)
  const [region, setRegion] = useState(home)
  const [availability, setAvailability] = useState(99.9)
  const [growth, setGrowth] = useState(20)

  async function propose() {
    setBusy(true)
    setFailure(null)
    const made = await apiFetch(`/analyses/${analysisId}/architectures`, ArchitectureVersionSchema, {
      method: 'POST',
      body: {
        region,
        allow_blocked: allowBlocked,
        workload_profile: {
          expected_users: Math.round(between(users, 1, 1e9, 1000)),
          peak_to_avg_ratio: between(peak, 1, 100, 3),
          region,
          monthly_data_growth_gb: between(growth, 0, 1e6, 5),
          availability_target: availability,
          avg_requests_per_user_per_day: 10
        }
      }
    })
    if (!made.ok) {
      setBusy(false)
      return setFailure(made)
    }
    router.push(`/projects/${projectId}/architectures/${made.data.architecture_id}/versions/${made.data.version_number}?build=1`)
  }

  return (
    <section aria-labelledby="handoff" className="space-y-4 rounded-xl border border-border-strong p-4 sm:p-5">
      <div className="flex flex-wrap items-center gap-4">
        <AgentAvatar agent={AGENTS.ARCHITECTURE} working={busy} />
        <div className="min-w-0 flex-1 basis-72 space-y-1">
          <h2 id="handoff" className="text-lg font-semibold">
            {allowBlocked ? 'See a design anyway' : 'Next: a design'}
          </h2>
          <p className="max-w-prose text-sm text-muted-foreground">
            {allowBlocked
              ? 'Something above still stops a deployment. The Architect agent can already draw a design; it cannot be deployed yet.'
              : 'The Architect agent proposes how to run this code and what that costs. Nothing is created.'}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {existingHref ? (
            <Button variant="outline" asChild>
              <Link href={existingHref}>Open the last design</Link>
            </Button>
          ) : null}
          <Button type="button" onClick={() => void propose()} disabled={busy}>
            {busy ? 'Designing…' : 'Propose a design'}
          </Button>
        </div>
      </div>
      <Disclosure title="How it will be used" count="you can leave these as they are">
        <div className="grid gap-4 pt-2 sm:grid-cols-2 lg:grid-cols-5">
          <NumberField label="People who use it" value={users} min={1} max={1e9} disabled={busy} onChange={setUsers} />
          <NumberField
            label="Busiest hour"
            hint="times the average"
            value={peak}
            min={1}
            max={100}
            disabled={busy}
            onChange={setPeak}
          />
          <Field label="AWS region">
            {(control) => (
              <Select {...control} value={region} disabled={busy} onChange={(event) => setRegion(event.target.value)}>
                {REGIONS.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Availability">
            {(control) => (
              <Select
                {...control}
                value={availability}
                disabled={busy}
                onChange={(event) => setAvailability(Number(event.target.value))}
              >
                <option value={99.9}>99.9%, one data center</option>
                <option value={99.99}>99.99%, two data centers</option>
              </Select>
            )}
          </Field>
          <NumberField label="New data (GB a month)" value={growth} min={0} max={1e6} disabled={busy} onChange={setGrowth} />
        </div>
      </Disclosure>
      {failure ? <ErrorState failure={failure} /> : null}
    </section>
  )
}
