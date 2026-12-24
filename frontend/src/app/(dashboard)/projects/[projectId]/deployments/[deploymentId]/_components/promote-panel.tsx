'use client'

import { useState } from 'react'

import { useGo } from '@/components/app/link'
import { CheckboxField, Field } from '@/components/app/field'
import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { DeploymentSchema, type Deployment, type Environment } from '@/lib/api/schemas'
import { hasReason } from '@/lib/deployments/helpers'
import { useText } from '#text'

/** Send a release that works to another environment. */
export function PromotePanel({ deployment, environments }: { deployment: Deployment; environments: Environment[] }) {
  const t = useText()
  const go = useGo()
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
    go(`/projects/${deployment.project_id}/deployments/${result.data.id}`)
  }

  return (
    <Section id="promote" title={t('Promote')}>
      <div className="space-y-4 rounded-xl border p-4">
        <p className="text-sm text-muted-foreground">
          {t(
            'The same version goes to another environment, with the size, variables and domain of that environment. It gets its own plan and its own approval.'
          )}
        </p>
        <Field label={t('Environment')}>
          {(control) => (
            <Select {...control} value={target} onChange={(event) => setTarget(event.target.value)}>
              {targets.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name} ({t(e.size)})
                </option>
              ))}
            </Select>
          )}
        </Field>
        {failure ? <ErrorState failure={failure} /> : null}
        {hasReason(failure, 'MISSING_VARIABLES') ? (
          <CheckboxField checked={allowMissing} onChange={(event) => setAllowMissing(event.target.checked)}>
            {t('Go on without these variables.')}
          </CheckboxField>
        ) : null}
        <Button variant="outline" className="w-full" disabled={busy || !target} onClick={() => void promote()}>
          {busy ? t('Planning…') : t('Plan the promotion')}
        </Button>
      </div>
    </Section>
  )
}
