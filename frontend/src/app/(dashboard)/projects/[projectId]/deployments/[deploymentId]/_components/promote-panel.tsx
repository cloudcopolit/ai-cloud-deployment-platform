'use client'

import { useRouter } from 'next/navigation'
import { useId, useState } from 'react'
import { ArrowUpRight } from 'lucide-react'

import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { DeploymentSchema, type Deployment, type Environment } from '@/lib/api/schemas'
import { hasReason } from '@/lib/deployments/helpers'

/** Send a release that works to another environment. */
export function PromotePanel({ deployment, environments }: { deployment: Deployment; environments: Environment[] }) {
  const router = useRouter()
  const id = useId()
  const targets = environments.filter((e) => e.id !== deployment.environment.id)
  const [target, setTarget] = useState(targets[0]?.id ?? '')
  const [allowMissing, setAllowMissing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  if (deployment.status !== 'SUCCESS' || !targets.length) return null

  async function promote() {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/deployments/${deployment.id}/promote`, DeploymentSchema, {
      method: 'POST',
      body: { environment_id: target, allow_missing_variables: allowMissing }
    })
    if (!result.ok) {
      setBusy(false)
      return setFailure(result)
    }
    router.push(`/projects/${deployment.project_id}/deployments/${result.data.id}`)
  }

  return (
    <Panel
      title="Promote"
      description="The same version goes to another environment, with that environment's size, variables and domain. It gets its own plan and its own approval."
    >
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-48 flex-1 space-y-1.5">
          <Label htmlFor={id}>Environment</Label>
          <Select id={id} value={target} onChange={(event) => setTarget(event.target.value)}>
            {targets.map((e) => (
              <option key={e.id} value={e.id}>
                {e.name} ({e.size})
              </option>
            ))}
          </Select>
        </div>
        <Button type="button" size="lg" disabled={busy || !target} onClick={() => void promote()}>
          <ArrowUpRight aria-hidden />
          {busy ? 'Planning…' : 'Plan the promotion'}
        </Button>
      </div>
      {failure ? <ErrorState failure={failure} /> : null}
      {hasReason(failure, 'MISSING_VARIABLES') ? (
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-1"
            checked={allowMissing}
            onChange={(event) => setAllowMissing(event.target.checked)}
          />
          Go on without these variables.
        </label>
      ) : null}
    </Panel>
  )
}
