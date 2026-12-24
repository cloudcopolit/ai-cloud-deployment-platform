'use client'

import Link, { useGo } from '@/components/app/link'
import { useState } from 'react'
import { ArrowDown, RotateCw } from 'lucide-react'

import { Cell, Cells } from '@/components/app/cells'
import { ConfirmAction } from '@/components/app/confirm-action'
import { Disclosure } from '@/components/app/disclosure'
import { CheckboxField } from '@/components/app/field'
import { Money, MoneyChange } from '@/components/app/money'
import { PageHeader } from '@/components/app/page-header'
import { Person } from '@/components/app/person'
import { Section } from '@/components/app/section'
import { ErrorState, Notice } from '@/components/app/states'
import { StepProgress, type StepState } from '@/components/app/step-progress'
import { Time } from '@/components/app/time'
import { Written } from '@/components/app/written'
import { DeploymentBadge, ProductionBand } from '@/components/deployments/badges'
import { DecisionPanel, type Decide } from '@/components/deployments/decision-panel'
import { ReleaseParts } from '@/components/deployments/release-parts'
import { DeploymentSteps } from '@/components/deployments/steps'
import { AskAbout } from '@/components/app/ask-about'
import { WhatToDo } from '@/components/guide/what-to-do'
import { InfrastructureCodeFolder } from '@/components/infrastructure/code-folder'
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
import { countChanges, countsText, groupChanges, planSentence, ruleText } from '@/lib/deployments/changes'
import { hasReason, shortId } from '@/lib/deployments/helpers'
import { deploymentStatus, visibleSteps } from '@/lib/deployments/status'
import { formatDuration, shortSha } from '@/lib/format'
import { may } from '@/lib/permissions'
import { useLive } from '@/lib/query/use-live'
import { useNow } from '@/lib/use-now'
import { useTurned } from '@/lib/use-turned'
import { AuditTrail, dangerParts, detailParts } from './plan-sections'
import { LiveBoard } from './live-board'
import { PromotePanel } from './promote-panel'
import { DestroyProof, InYourAccount, Live } from './result'
import { useText } from '#text'

/** Approved, and not at its end. */
const MAKING = new Set(['APPLY_QUEUED', 'APPLYING', 'VERIFY_QUEUED', 'VERIFYING'])
const CANCELLABLE = new Set(['SOURCE_QUEUED', 'FETCHING_SOURCE', 'QUEUED', 'BUILDING', 'PLANNING', 'APPLY_QUEUED'])
const AGAIN = new Set(['FAILED', 'TIMED_OUT', 'CANCELLED', 'BLOCKED'])
const STEP: Record<string, StepState> = { SUCCESS: 'done', SKIPPED: 'done', FAILED: 'failed', RUNNING: 'running' }

function Title({ deployment: d }: { deployment: Deployment }) {
  const t = useText()
  const sha = (
    <code dir="ltr" className="font-mono text-[1.375rem]">
      {shortSha(d.commit_sha)}
    </code>
  )
  return (
    <>
      <span>
        {t.rich(d.kind === 'rollback' ? 'Back to {release} in {environment}' : 'Release {release} to {environment}', {
          release: sha,
          environment: <bdi>{d.environment.name}</bdi>
        })}
      </span>
      <DeploymentBadge status={d.status} moving={!d.terminal} />
    </>
  )
}

function Origin({ deployment: d }: { deployment: Deployment }) {
  const t = useText()
  const link = (id: string) => (
    <Link href={`/projects/${d.project_id}/deployments/${id}`} className="font-mono underline underline-offset-4">
      {shortId(id)}
    </Link>
  )
  if (d.rollback_target_id) return t.rich('an earlier release, {release}', { release: link(d.rollback_target_id) })
  if (d.promoted_from_id) return t.rich('promoted from {release}', { release: link(d.promoted_from_id) })
  if (d.trigger_type === 'AUTO') return t('followed new code')
  return t('commit {commit}', { commit: shortSha(d.commit_sha) })
}

function Facts({ deployment: d, project, now }: { deployment: Deployment; project: string; now: number }) {
  const t = useText()
  const steps = visibleSteps(d.steps)
  const started = d.started_at ? Date.parse(d.started_at) : null
  const ended = d.terminal && d.completed_at ? Date.parse(d.completed_at) : now
  const approval = d.approval
  const cost = d.cost_estimate
  return (
    <Cells label={t('About this deployment')}>
      <Cell label={t('Where')} detail={d.server_name ? t('on your own server') : t('in your AWS account')}>
        {d.server_name ?? d.region ?? '—'}
      </Cell>
      <Cell label={t('Application')} detail={<Origin deployment={d} />}>
        {project}
      </Cell>
      <Cell label={t('Requested by')} detail={<Time at={d.created_at} />}>
        <Person actor={d.requested_by} />
      </Cell>
      {approval?.status === 'APPROVED' ? (
        <Cell label={t('Approved by')} detail={<Time at={approval.decided_at} show="exact" />}>
          <Person actor={approval.by} />
        </Cell>
      ) : (
        <Cell label={t('Open to')} detail={d.access === 'public' ? null : t.list(d.allowed_cidrs)}>
          {d.access === 'public' ? t('Everybody') : t('Only listed addresses')}
        </Cell>
      )}
      <Cell
        label={t('Price a month')}
        detail={
          cost && !d.server_id ? (
            <>{t.rich('{change} with this plan', { change: <MoneyChange usd={cost.monthly_change} /> })}</>
          ) : null
        }
      >
        {d.server_id ? t('Your server') : <Money usd={cost?.monthly_total ?? null} />}
      </Cell>
      <Cell
        label={t('Steps')}
        detail={started ? <span className="tabular-nums">{formatDuration(ended - started, t)}</span> : null}
      >
        <StepProgress label={t('Steps of this deployment')} steps={steps.map((step) => STEP[step.status] ?? 'waiting')} />
      </Cell>
    </Cells>
  )
}

export function DeploymentPageView({
  initial,
  initialAudit,
  project,
  environments
}: {
  initial: Deployment
  initialAudit: AuditEntry[]
  project: string
  environments: Environment[]
}) {
  const t = useText()
  const go = useGo()
  const path = `/deployments/${initial.id}`
  // somebody else can decide or start it while this page is open
  const asks = (now: Deployment = initial) => !now.terminal || now.status === 'AWAITING_APPROVAL'
  const live = useLive({
    path,
    schema: DeploymentSchema,
    initial,
    live: asks,
    pace: (now = initial) => ({ slowest: now.terminal ? 15_000 : 6000 })
  })
  const d = live.data ?? initial
  const { data: audit = initialAudit, refresh: readAudit } = useLive({
    path: `${path}/audit`,
    schema: AuditEntrySchema.array(),
    initial: initialAudit,
    live: asks(d),
    pace: { slowest: d.terminal ? 15_000 : 6000 }
  })
  const [refused, setFailure] = useState<ApiFailure | null>(null)
  const failure = refused ?? live.failure
  const refresh = () => Promise.all([live.refresh(), readAudit()])
  useTurned(d.terminal, readAudit)
  const [busy, setBusy] = useState('')
  const [allowMissing, setAllowMissing] = useState(false)
  const now = useNow(!d.terminal)
  const canDeploy = may(d, 'deploy')

  const decide: Decide = async (decision, reason) => {
    const body = { decision, reason, plan_hash: d.plan_hash }
    const result = await apiFetch(`${path}/approve`, ApprovalSchema, { method: 'POST', body })
    if (!result.ok) return result.message
    await refresh()
  }
  const start = async () => {
    const result = await apiFetch(`${path}/apply`, DeploymentSchema, { method: 'POST' })
    if (!result.ok) return result.message
    await refresh()
  }
  async function cancel() {
    const result = await apiFetch(`${path}/cancel`, DeploymentSchema, { method: 'POST' })
    if (!result.ok) return result.message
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
      setBusy('')
      return setFailure(result)
    }
    go(`/projects/${d.project_id}/deployments/${result.data.id}`)
  }

  const changes = groupChanges(d.plan_summary?.resources ?? [], d.access)
  const counts = countChanges(changes)
  // a blocked plan says which rule it breaks, not only that it does
  const broken =
    d.status === 'BLOCKED'
      ? (d.policy_results ?? [])
          .filter((rule) => !rule.passed)
          .map((rule) => ruleText(rule.message, d.plan_summary?.resources ?? [], t))
      : []
  const { sentence } = deploymentStatus(d.status)
  const waits = d.status === 'AWAITING_APPROVAL' && Boolean(d.plan_hash)
  const planned = d.plan_summary !== null
  const danger = planned ? dangerParts(d, changes, t) : []
  const details = planned ? detailParts(d, changes, t) : []
  const steps = <DeploymentSteps steps={d.steps} now={now} />
  const applied = d.steps.find((step) => step.step_type === 'APPLY')?.status
  // from the approval on, and for as long as somebody looks; a server has no such parts to show
  const board =
    !d.details_hidden &&
    !d.server_name &&
    !d.status.startsWith('DESTROY') &&
    (MAKING.has(d.status) || (applied !== undefined && applied !== 'QUEUED' && (d.status === 'FAILED' || !initial.terminal)))
  const code =
    planned && !d.server_name ? (
      <Section id="code" title={t('Terraform code')}>
        <InfrastructureCodeFolder path={`/deployments/${d.id}/code`} title={t('Read the code of this deployment')} />
      </Section>
    ) : null
  const plan = (parts: typeof danger, from: number) =>
    parts.map((part, i) => (
      <Section key={part.id} id={part.id} number={from + i} title={part.title}>
        {part.body}
      </Section>
    ))

  return (
    <article className="space-y-6">
      {d.environment.size === 'production' ? <ProductionBand /> : null}
      <PageHeader
        title={<Title deployment={d} />}
        description={<span role="status">{waits ? planSentence(changes, t) : sentence ? t(sentence) : null}</span>}
        actions={
          canDeploy && AGAIN.has(d.status) ? (
            <Button variant="outline" disabled={busy !== ''} onClick={() => void again()}>
              <RotateCw aria-hidden /> {busy ? t('Starting…') : t('Deploy again')}
            </Button>
          ) : canDeploy && CANCELLABLE.has(d.status) ? (
            <ConfirmAction
              strength="ask"
              title={t('Cancel this deployment?')}
              consequences={<p>{t('What runs now goes on running. Nothing of this release has changed it yet.')}</p>}
              cancel={t('Let it go on')}
              confirm={t('Cancel deployment')}
              working={t('Cancelling…')}
              onConfirm={cancel}
            >
              <Button variant="outline" disabled={d.cancel_requested}>
                {d.cancel_requested ? t('Cancelling…') : t('Cancel…')}
              </Button>
            </ConfirmAction>
          ) : null
        }
      />
      {failure ? <ErrorState failure={failure} /> : null}
      {hasReason(failure, 'MISSING_VARIABLES') || allowMissing ? (
        <CheckboxField checked={allowMissing} onChange={(event) => setAllowMissing(event.target.checked)}>
          {t('Deploy without these variables; the application does not need them.')}
        </CheckboxField>
      ) : null}

      <Facts deployment={d} project={project} now={now} />

      {d.error_code || d.error_message ? (
        <div role="alert" className="space-y-1.5 rounded-xl border border-destructive/50 p-4">
          {broken.length ? (
            broken.map((message) => <Written key={message} as="p" text={message} className="max-w-prose" />)
          ) : (
            <Written as="p" text={d.error_message ?? t('It stopped without a message.')} className="max-w-prose" />
          )}
          <p className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
            <WhatToDo code={d.error_code} />
            <AskAbout question={t('What happened here, and what can I do?')}>{t('Ask the assistant')}</AskAbout>
            <code className="font-mono text-xs text-muted-foreground">{d.error_code}</code>
          </p>
        </div>
      ) : null}
      <Live deployment={d} />
      {d.known_problems.length ? (
        <Notice tone="warning" title={t('It will start, but it will not work like this')}>
          <ul className="mt-1 space-y-2">
            {d.known_problems.map((problem) => (
              <li key={problem.message}>
                <Written text={`${problem.message} ${problem.suggested_action ?? ''}`} />
              </li>
            ))}
          </ul>
        </Notice>
      ) : null}
      <DestroyProof deployment={d} />
      {d.details_hidden ? (
        <Notice title={t('Logs and addresses are hidden')}>
          {t('{environment} is restricted. An admin can give you a role in it.', { environment: d.environment.name })}
        </Notice>
      ) : null}

      {waits ? (
        // on a phone the decision comes after the danger and before the details
        <div className="grid gap-x-10 gap-y-8 wide:grid-cols-[minmax(0,1fr)_23rem] wide:grid-rows-[auto_1fr]">
          <div className="min-w-0 space-y-8">{plan(danger, 1)}</div>
          <div id="decision" className="scroll-mt-20 wide:col-start-2 wide:row-span-2 wide:row-start-1">
            <div className="wide:sticky wide:top-20">
              <DecisionPanel deployment={d} changes={changes} decide={decide} start={start} />
            </div>
          </div>
          <div className="min-w-0 space-y-8">
            {plan(details, danger.length + 1)}
            <Section id="runs" title={t('What this release runs')}>
              <ReleaseParts deployment={d} />
            </Section>
            <Section id="steps" title={t('Steps so far')}>
              {steps}
            </Section>
            {code}
            <Section id="who" title={t('Who did what')}>
              <AuditTrail entries={audit} />
            </Section>
          </div>
        </div>
      ) : (
        <>
          {board ? <LiveBoard deployment={d} /> : null}
          <div className="grid gap-x-10 gap-y-8 wide:grid-cols-[minmax(0,1fr)_23rem]">
            <div className="min-w-0 space-y-8">
              <Section id="steps" title={t('Steps')}>
                {steps}
              </Section>
              {planned ? (
                <Disclosure
                  title={<span className="text-lg font-semibold">{t('The plan')}</span>}
                  count={countsText(counts, t)}
                  open={d.status === 'BLOCKED'}
                >
                  <div className="space-y-8 pt-3">{plan([...danger, ...details], 1)}</div>
                </Disclosure>
              ) : null}
              {code}
              <Section id="who" title={t('Who did what')}>
                <AuditTrail entries={audit} />
              </Section>
              <InYourAccount deployment={d} />
            </div>
            <div className="space-y-8">
              <Section id="runs" title={d.status === 'DESTROYED' ? t('What this release ran') : t('What this release runs')}>
                <ReleaseParts deployment={d} />
              </Section>
              {canDeploy ? <PromotePanel deployment={d} environments={environments} /> : null}
            </div>
          </div>
        </>
      )}

      {waits ? (
        <a
          href="#decision"
          className="sticky bottom-0 z-20 -mx-4 flex min-h-12 items-center justify-between gap-3 border-t border-border-strong bg-popover px-4 text-sm font-medium sm:-mx-6 sm:px-6 wide:hidden print:hidden"
        >
          <span>{countsText(counts, t)}</span>
          <span className="inline-flex items-center gap-1 whitespace-nowrap text-info">
            {t('To the decision')} <ArrowDown className="size-4" aria-hidden />
          </span>
        </a>
      ) : null}
    </article>
  )
}
