'use client'

import { useRouter } from 'next/navigation'
import { useId, useState } from 'react'
import { ExternalLink, RotateCcw } from 'lucide-react'
import { z } from 'zod'

import { EmptyState, ErrorState, Notice } from '@/components/app/states'
import { DeploymentRow } from '@/components/deployments/deployment-row'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { DeploymentSchema, type DeploymentSummary, type Environment } from '@/lib/api/schemas'
import { rollbackCandidates, shortId } from '@/lib/deployments/helpers'
import { formatRelative, shortSha } from '@/lib/format'
import { may } from '@/lib/permissions'

function Rollback({ environment, deployments }: { environment: Environment; deployments: DeploymentSummary[] }) {
  const router = useRouter()
  const id = useId()
  const candidates = rollbackCandidates(deployments, environment)
  const [target, setTarget] = useState(candidates[0]?.id ?? '')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  if (!candidates.length) return null

  async function rollback() {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/environments/${environment.id}/rollback`, DeploymentSchema, {
      method: 'POST',
      body: { target_deployment_id: target }
    })
    if (!result.ok) {
      setBusy(false)
      return setFailure(result)
    }
    router.push(`/projects/${environment.project_id}/deployments/${result.data.id}`)
  }

  return (
    <Panel
      title="Go back to an earlier release"
      description="Brings back its image, variables and secrets together. The database keeps today's data and structure. You approve the plan first, like any deployment."
    >
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-56 flex-1 space-y-1.5">
          <Label htmlFor={id}>Release</Label>
          <Select id={id} value={target} onChange={(event) => setTarget(event.target.value)}>
            {candidates.map((d) => (
              <option key={d.id} value={d.id}>
                {shortSha(d.commit_sha)} · {formatRelative(d.created_at)} · {shortId(d.id)}
              </option>
            ))}
          </Select>
        </div>
        <Button type="button" variant="outline" size="lg" disabled={busy} onClick={() => void rollback()}>
          <RotateCcw aria-hidden /> {busy ? 'Planning…' : 'Plan the rollback'}
        </Button>
      </div>
      {failure ? <ErrorState failure={failure} /> : null}
    </Panel>
  )
}

/** Destroy the infrastructure, or remove an environment that has none. */
function DangerZone({ environment: e }: { environment: Environment }) {
  const router = useRouter()
  const id = useId()
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  async function destroy() {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/environments/${e.id}/destroy`, DeploymentSchema, {
      method: 'POST',
      body: { confirm: name }
    })
    if (!result.ok) {
      setBusy(false)
      return setFailure(result)
    }
    router.push(`/projects/${e.project_id}/deployments/${result.data.id}`)
  }

  async function remove() {
    setBusy(true)
    setFailure(null)
    const result = await apiFetch(`/environments/${e.id}`, z.unknown(), { method: 'DELETE' })
    if (!result.ok) {
      setBusy(false)
      return setFailure(result)
    }
    router.push(`/projects/${e.project_id}/environments`)
    router.refresh()
  }

  if (!e.has_infrastructure) {
    return (
      <Panel
        title="Remove this environment"
        description="Nothing of it runs in AWS. Its deployments stay in the history; its secrets are deleted from your account."
      >
        <Button type="button" variant="destructive" size="lg" disabled={busy} onClick={() => void remove()}>
          {busy ? 'Removing…' : 'Remove environment'}
        </Button>
        {failure ? <ErrorState failure={failure} /> : null}
      </Panel>
    )
  }
  const backup = e.settings.database.final_snapshot
    ? 'A last snapshot of the database is kept in your account.'
    : 'The database is deleted without a snapshot; turn on "final snapshot" in the settings to keep one.'
  return (
    <Panel
      title="Destroy"
      className="border-destructive/40"
      description={`Deletes everything this environment has in AWS, including its database and secrets, and then proves that nothing is left. ${backup}`}
    >
      {e.protected ? (
        <p className="text-sm">This environment is protected. An owner can lift the protection under “Size and access”.</p>
      ) : (
        <div className="flex flex-wrap items-end gap-2">
          <div className="space-y-1.5">
            <Label htmlFor={id}>
              Type <span className="font-mono">{e.name}</span> to confirm
            </Label>
            <Input id={id} value={name} autoComplete="off" onChange={(event) => setName(event.target.value)} />
          </div>
          <Button
            type="button"
            variant="destructive"
            size="lg"
            disabled={name !== e.name || busy}
            onClick={() => void destroy()}
          >
            {busy ? 'Starting…' : 'Destroy environment'}
          </Button>
        </div>
      )}
      {failure ? <ErrorState failure={failure} /> : null}
    </Panel>
  )
}

export function OverviewPanel({
  environment: e,
  pendingVariables,
  deployments
}: {
  environment: Environment
  pendingVariables: boolean
  deployments: DeploymentSummary[]
}) {
  const waiting = [
    pendingVariables ? 'variables' : null,
    e.pending_settings.length ? `settings (${e.pending_settings.join(', ')})` : null
  ].filter(Boolean)
  return (
    <div className="space-y-6">
      {waiting.length ? (
        <Notice tone="warning" title="Changes are waiting for a deployment">
          Changed since the running release: {waiting.join(' and ')}. Deploy again to apply them.
        </Notice>
      ) : null}
      <Panel title="Address">
        {e.url ? (
          <a
            href={e.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 font-mono text-sm break-all text-primary underline-offset-4 hover:underline"
          >
            {e.url} <ExternalLink className="size-3.5 shrink-0" aria-hidden />
          </a>
        ) : (
          <p className="text-sm text-muted-foreground">
            Nothing runs here. Open an architecture of this project and choose “Deploy this architecture”.
          </p>
        )}
      </Panel>
      <section aria-labelledby="history" className="space-y-3">
        <h2 id="history" className="font-semibold">
          History
        </h2>
        {deployments.length ? (
          <ul className="divide-y rounded-xl border bg-card">
            {deployments.slice(0, 10).map((d) => (
              <DeploymentRow key={d.id} deployment={d} showEnvironment={false} />
            ))}
          </ul>
        ) : (
          <EmptyState title="No deployments yet" />
        )}
      </section>
      {may(e, 'deploy') && e.has_infrastructure ? <Rollback environment={e} deployments={deployments} /> : null}
      {may(e, 'environments') ? <DangerZone environment={e} /> : null}
    </div>
  )
}
