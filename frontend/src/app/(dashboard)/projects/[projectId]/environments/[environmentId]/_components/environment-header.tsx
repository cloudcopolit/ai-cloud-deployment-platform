'use client'

import Link, { useGo } from '@/components/app/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { ExternalLink, Lock } from 'lucide-react'

import { CopyButton } from '@/components/app/copy-button'
import { Field } from '@/components/app/field'
import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { EnvironmentBadge } from '@/components/deployments/badges'
import { OwnAddresses } from '@/components/deployments/own-addresses'
import { PreviewActions } from '@/components/deployments/preview-list'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Select } from '@/components/ui/select'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { DeliverySchema, DeploymentSchema, type DeploymentSummary, type Environment } from '@/lib/api/schemas'
import { rollbackCandidates } from '@/lib/deployments/helpers'
import { formatRelative, shortSha } from '@/lib/format'
import { loadPage } from '@/lib/load-page'
import { may } from '@/lib/permissions'

/** The way back, planned and approved like everything else. */
function GoBack({ environment, candidates }: { environment: Environment; candidates: DeploymentSummary[] }) {
  const go = useGo()
  const [target, setTarget] = useState(candidates[0]?.id ?? '')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)

  async function plan() {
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
    go(`/projects/${environment.project_id}/deployments/${result.data.id}`)
  }

  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="outline">Go back…</Button>
      </DialogTrigger>
      <DialogContent className="p-5 sm:max-w-md">
        <DialogTitle>Go back to an earlier release</DialogTitle>
        <DialogDescription>
          Its image, variables and secrets come back together. The database keeps today&apos;s data and structure. You see the
          plan and approve it first.
        </DialogDescription>
        <Field label="Release">
          {(control) => (
            <Select {...control} value={target} onChange={(event) => setTarget(event.target.value)}>
              {candidates.map((d) => (
                <option key={d.id} value={d.id}>
                  {shortSha(d.commit_sha)}, {formatRelative(d.created_at)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {failure ? <ErrorState failure={failure} /> : null}
        <Button disabled={busy || !target} onClick={() => void plan()}>
          {busy ? 'Planning…' : 'Plan the way back'}
        </Button>
      </DialogContent>
    </Dialog>
  )
}

export function EnvironmentHeader({
  environment: e,
  project,
  deployments,
  followsCode
}: {
  environment: Environment
  project: string
  deployments: DeploymentSummary[]
  /** a release exists that new code can follow */
  followsCode: boolean
}) {
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const candidates = rollbackCandidates(deployments, e)
  // a page has one main action: while a plan waits, that is the plan
  const waits = deployments.some((d) => d.environment.id === e.id && d.status === 'AWAITING_APPROVAL')

  async function newest() {
    setBusy(true)
    setFailure(null)
    const started = await apiFetch(`/environments/${e.id}/deliveries`, DeliverySchema, { method: 'POST' })
    if (started.ok) return loadPage(`/projects/${e.project_id}/environments/${e.id}?tab=delivery`)
    setBusy(false)
    setFailure(started)
  }

  return (
    <>
      <PageHeader
        title={
          <>
            <span>{project}</span>
            <EnvironmentBadge name={e.name} size={e.size} />
            {e.protected ? (
              <span className="inline-flex items-center gap-1 text-xs font-normal text-muted-foreground">
                <Lock className="size-3.5" aria-hidden /> protected
              </span>
            ) : null}
          </>
        }
        description={
          e.url ? (
            <span className="flex flex-wrap items-center gap-x-1 text-sm">
              <a
                href={e.url}
                target="_blank"
                rel="noreferrer"
                dir="ltr"
                className="inline-flex min-h-6 items-center gap-1.5 font-mono break-all text-info underline-offset-4 hover:underline"
              >
                {e.url} <ExternalLink className="size-3.5 shrink-0" aria-hidden />
              </a>
              <CopyButton text={e.url} what="the address" />
              <OwnAddresses addresses={e.addresses} />
            </span>
          ) : (
            'Nothing answers here yet.'
          )
        }
        actions={
          e.preview ? (
            may(e, 'deploy') ? (
              <PreviewActions environmentId={e.id} name={e.name} onChange={() => router.refresh()} />
            ) : null
          ) : may(e, 'deploy') ? (
            <>
              {e.has_infrastructure && candidates.length ? <GoBack environment={e} candidates={candidates} /> : null}
              {followsCode ? (
                <Button variant={waits ? 'outline' : 'default'} disabled={busy} onClick={() => void newest()}>
                  {busy ? 'Starting…' : 'Release the newest commit'}
                </Button>
              ) : (
                <Button asChild>
                  <Link href={`/projects/${e.project_id}/deployments/new?environment=${e.id}`}>Plan the first release</Link>
                </Button>
              )}
            </>
          ) : null
        }
      />
      {e.preview ? (
        <p className="text-sm text-muted-foreground">
          The copy for pull request {e.preview.number}: <span dir="auto">{e.preview.title}</span>. It takes its variables from the
          environment it was made from, and goes away <Time at={e.expires_at ?? null} show="exact" />.
        </p>
      ) : null}
      {failure ? <ErrorState failure={failure} /> : null}
    </>
  )
}
