'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useCallback, useState } from 'react'
import { Check, ExternalLink, RotateCw, X } from 'lucide-react'

import { WhatToDo } from '@/components/guide/what-to-do'
import { ErrorState, Notice } from '@/components/app/states'
import { DeploymentBadge, EnvironmentBadge } from '@/components/deployments/badges'
import { Panel } from '@/components/deployments/panel'
import { ChangesPanel, CostPanel, RulesPanel } from '@/components/deployments/plan-review'
import { ReleasePanel } from '@/components/deployments/release-panel'
import { DeploymentSteps } from '@/components/deployments/steps'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import {
  ApprovalSchema,
  AuditEntrySchema,
  DeploymentSchema,
  type AuditEntry,
  type Deployment,
  type Environment
} from '@/lib/api/schemas'
import { hasReason, shortId } from '@/lib/deployments/helpers'
import { deploymentStatus, visibleSteps } from '@/lib/deployments/status'
import { formatDuration, shortSha } from '@/lib/format'
import { may } from '@/lib/permissions'
import { useNow } from '@/lib/use-now'
import { usePoll } from '@/lib/use-poll'
import { cn } from '@/lib/utils'
import { ApprovalPanel } from './approval-panel'
import { PromotePanel } from './promote-panel'

const CANCELLABLE = new Set([
  'SOURCE_QUEUED',
  'FETCHING_SOURCE',
  'QUEUED',
  'BUILDING',
  'PLANNING',
  'APPLY_QUEUED'
])
const AGAIN = new Set(['FAILED', 'TIMED_OUT', 'CANCELLED', 'BLOCKED'])

function Origin({ deployment: d }: { deployment: Deployment }) {
  const link = (id: string) => (
    <Link href={`/projects/${d.project_id}/deployments/${id}`} className="font-mono underline underline-offset-4">
      {shortId(id)}
    </Link>
  )
  if (d.rollback_target_id) return <>{d.trigger_type === 'AUTO' ? 'By itself: brings' : 'Brings'} back release {link(d.rollback_target_id)}. </>
  if (d.promoted_from_id) return <>Promoted from {link(d.promoted_from_id)}. </>
  if (d.trigger_type === 'AUTO') return <>Followed new code. </>
  return null
}

function Header({ deployment: d, now }: { deployment: Deployment; now: number }) {
  const status = deploymentStatus(d.status)
  const steps = visibleSteps(d.steps)
  const done = steps.filter((s) => s.status === 'SUCCESS' || s.status === 'SKIPPED').length
  const started = d.started_at ? Date.parse(d.started_at) : null
  const ended = d.terminal && d.completed_at ? Date.parse(d.completed_at) : now
  return (
    <div className="rounded-2xl border bg-card p-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-0 basis-full sm:flex-1 sm:basis-0">
          <p className={cn('font-medium', !d.terminal && 'shimmer-text')} role="status" aria-live="polite">
            {status.sentence}
          </p>
          <p className="text-sm text-muted-foreground">
            <Origin deployment={d} />
            Commit <span className="font-mono">{shortSha(d.commit_sha)}</span>
            {' '}· {d.server_name ?? d.region} ·{' '}
            {d.access === 'public' ? 'open to everyone' : 'only for listed addresses'}
          </p>
        </div>
        {started ? (
          <span className="font-mono text-sm text-muted-foreground tabular-nums">{formatDuration(ended - started)}</span>
        ) : null}
        <EnvironmentBadge name={d.environment.name} size={d.environment.size} />
        <DeploymentBadge status={d.status} moving={!d.terminal} />
      </div>
      <div
        role="progressbar"
        aria-label="Steps finished"
        aria-valuemin={0}
        aria-valuemax={steps.length}
        aria-valuenow={done}
        className="mt-3 h-1.5 overflow-hidden rounded-full bg-muted"
      >
        <div
          className={cn(
            'h-full rounded-full transition-[width] duration-500',
            status.tone === 'bad' ? 'bg-destructive' : status.tone === 'ok' ? 'bg-success' : 'bg-brand-gradient'
          )}
          style={{ width: `${Math.round((done / Math.max(1, steps.length)) * 100)}%` }}
        />
      </div>
    </div>
  )
}

function DestroyProof({ deployment: d }: { deployment: Deployment }) {
  const proof = d.destroy_check
  if (!proof) return null
  return (
    <Panel
      title="Proof that nothing is left"
      className={proof.clean ? 'border-success/50' : 'border-destructive/50'}
      description={`Asked ${d.server_name ?? 'AWS'} for everything marked with this environment${proof.checked_at ? `, ${new Date(proof.checked_at).toLocaleString()}` : ''}.`}
    >
      <p className="flex gap-2 text-sm">
        {proof.clean ? (
          <Check className="mt-0.5 size-4 text-success" aria-hidden />
        ) : (
          <X className="mt-0.5 size-4 text-destructive" aria-hidden />
        )}
        {proof.clean ? 'Nothing is left.' : `${proof.remaining.length} resource(s) are still there.`}
      </p>
      {proof.remaining.length ? (
        <ul className="font-mono text-xs break-all text-destructive">
          {proof.remaining.map((arn) => (
            <li key={arn}>{arn}</li>
          ))}
        </ul>
      ) : null}
      {proof.kept.length ? (
        <div className="text-sm">
          <p>Kept because you asked for it, or because it is free:</p>
          <ul className="font-mono text-xs break-all text-muted-foreground">
            {proof.kept.map((arn) => (
              <li key={arn}>{arn}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </Panel>
  )
}

function Evidence({ deployment: d, audit }: { deployment: Deployment; audit: AuditEntry[] }) {
  return (
    <details className="rounded-2xl border bg-card p-4 sm:p-5">
      <summary className="cursor-pointer font-semibold">Audit trail and technical details</summary>
      <div className="mt-4 grid gap-6 lg:grid-cols-2">
        <div className="space-y-2">
          <h3 className="text-sm font-medium">Who did what</h3>
          <ol className="space-y-1.5 text-sm">
            {audit.map((entry) => (
              <li key={entry.id} className="flex flex-wrap items-baseline gap-x-3">
                <span className="font-mono text-xs text-muted-foreground">
                  {new Date(entry.created_at).toLocaleTimeString()}
                </span>
                <span>{entry.action.replaceAll('_', ' ').toLowerCase()}</span>
                {entry.plan_hash ? (
                  <span className="font-mono text-xs text-muted-foreground">plan {entry.plan_hash.slice(0, 12)}</span>
                ) : null}
              </li>
            ))}
          </ol>
          <p className="text-xs text-muted-foreground">
            Entries are chained by hash: none can be changed or removed later without breaking the chain.
          </p>
        </div>
        <div className="space-y-2 text-sm">
          <h3 className="font-medium">{d.server_name ? `On ${d.server_name}` : 'In your AWS account'}</h3>
          {d.sessions.length ? (
            <>
              <p className="text-xs text-muted-foreground">CloudTrail shows CloudPilot&apos;s work under these names:</p>
              <ul className="space-y-1 font-mono text-xs">
                {d.sessions.map((s) => (
                  <li key={s.session_name}>{s.session_name}</li>
                ))}
              </ul>
            </>
          ) : null}
          {d.resources.length ? (
            <ul tabIndex={0} aria-label="Resources" className="max-h-60 space-y-1 overflow-y-auto font-mono text-xs">
              {d.resources.map((r) => (
                <li key={r.id} className={cn('truncate', r.status === 'DESTROYED' && 'text-muted-foreground line-through')}>
                  {r.resource_name}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      </div>
    </details>
  )
}

export function DeploymentLive({
  initial,
  initialAudit,
  environments
}: {
  initial: Deployment
  initialAudit: AuditEntry[]
  environments: Environment[]
}) {
  const router = useRouter()
  const [d, setD] = useState(initial)
  const canDeploy = may(d, 'deploy')
  const [audit, setAudit] = useState(initialAudit)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [allowMissing, setAllowMissing] = useState(false)
  const now = useNow(!d.terminal)
  const environmentHref = `/projects/${d.project_id}/environments/${d.environment.id}`

  const refresh = useCallback(
    async (signal?: AbortSignal) => {
      const [latest, trail] = await Promise.all([
        apiFetch(`/deployments/${d.id}`, DeploymentSchema, { signal }),
        apiFetch(`/deployments/${d.id}/audit`, AuditEntrySchema.array(), { signal })
      ])
      if (!latest.ok) {
        setFailure(latest)
        return { done: false, changed: false }
      }
      setFailure(null)
      const changed = JSON.stringify(latest.data.steps) !== JSON.stringify(d.steps)
      setD(latest.data)
      if (trail.ok) setAudit(trail.data)
      return { done: latest.data.terminal, changed }
    },
    [d.id, d.steps]
  )
  usePoll(refresh, { enabled: !d.terminal })

  async function act(name: string, path: string, body?: unknown) {
    setBusy(name)
    setFailure(null)
    const deciding = name === 'approve' || name === 'reject'
    const result = deciding
      ? await apiFetch(path, ApprovalSchema, { method: 'POST', body })
      : await apiFetch(path, DeploymentSchema, { method: 'POST', body })
    setBusy(null)
    if (!result.ok) return setFailure(result)
    await refresh()
  }

  /** The same version with the environment's settings and variables of today. */
  async function again() {
    setBusy('again')
    setFailure(null)
    const result = await apiFetch(`/projects/${d.project_id}/deployments`, DeploymentSchema, {
      method: 'POST',
      body: {
        environment_id: d.environment.id,
        architecture_version_id: d.architecture_version_id,
        analysis_id: d.analysis_id,
        allow_missing_variables: allowMissing,
        ...(d.from_repository ? {} : { source: { type: 'image', image_uri: d.services[0]?.image_uri } })
      }
    })
    if (!result.ok) {
      setBusy(null)
      return setFailure(result)
    }
    router.push(`/projects/${d.project_id}/deployments/${result.data.id}`)
  }

  return (
    <div className="space-y-6">
      <Header deployment={d} now={now} />
      {failure ? <ErrorState failure={failure} /> : null}
      {hasReason(failure, 'MISSING_VARIABLES') || allowMissing ? (
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-1"
            checked={allowMissing}
            onChange={(event) => setAllowMissing(event.target.checked)}
          />
          Deploy without these variables; the application does not need them.
        </label>
      ) : null}

      {d.error_message && !d.steps.some((step) => step.error_message === d.error_message) ? (
        <div role="alert" className="rounded-xl border border-destructive/40 bg-destructive/5 p-4 text-sm">
          <p>{d.error_message}</p>
          <p className="mt-1 font-mono text-xs text-muted-foreground">{d.error_code}</p>
        </div>
      ) : null}
      <WhatToDo code={d.error_code} />

      {d.url ? (
        <section aria-label="Address" className="rounded-2xl border border-success/50 bg-card p-5">
          <p className="font-display text-lg font-semibold">Your application is live</p>
          <a
            href={d.url}
            target="_blank"
            rel="noreferrer"
            className="mt-1 inline-flex items-center gap-1.5 font-mono text-sm break-all text-primary underline-offset-4 hover:underline"
          >
            {d.url} <ExternalLink className="size-3.5 shrink-0" aria-hidden />
          </a>
          <p className="mt-2 text-sm text-muted-foreground">
            Change its size, variables or domain, roll back or destroy it on the{' '}
            <Link href={environmentHref} className="underline underline-offset-4">
              {d.environment.name} environment&apos;s page
            </Link>
            .
          </p>
        </section>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        {/* on a phone the decision comes before the details */}
        <div className="min-w-0 space-y-6 max-xl:order-2">
          {d.details_hidden ? (
            <Notice title="Logs and addresses are hidden">
              {d.environment.name} is restricted. An admin can give you a role in it.
            </Notice>
          ) : null}
          <Panel
            title="Steps"
            actions={
              canDeploy && AGAIN.has(d.status) ? (
                <Button type="button" variant="outline" size="sm" disabled={busy !== null} onClick={() => void again()}>
                  <RotateCw aria-hidden /> {busy === 'again' ? 'Starting…' : 'Deploy again'}
                </Button>
              ) : canDeploy && CANCELLABLE.has(d.status) ? (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy !== null || d.cancel_requested}
                  onClick={() => void act('cancel', `/deployments/${d.id}/cancel`)}
                >
                  {busy === 'cancel' || d.cancel_requested ? 'Cancelling…' : 'Cancel'}
                </Button>
              ) : null
            }
          >
            <DeploymentSteps steps={d.steps} now={now} />
          </Panel>
          <ReleasePanel deployment={d} />
          <ChangesPanel deployment={d} />
        </div>
        <div className="space-y-6">
          <ApprovalPanel deployment={d} busy={busy} act={act} />
          <CostPanel deployment={d} />
          <RulesPanel deployment={d} />
          {canDeploy ? <PromotePanel deployment={d} environments={environments} /> : null}
        </div>
      </div>

      <DestroyProof deployment={d} />
      <Evidence deployment={d} audit={audit} />
    </div>
  )
}
