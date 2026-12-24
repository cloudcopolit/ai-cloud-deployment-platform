'use client'

import Link, { useGo } from '@/components/app/link'
import { useRouter } from 'next/navigation'
import { OctagonX, TriangleAlert } from 'lucide-react'
import { z } from 'zod'

import { Cell, Cells } from '@/components/app/cells'
import { ConfirmAction } from '@/components/app/confirm-action'
import { DataTable } from '@/components/app/data-table'
import { Money } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { Section } from '@/components/app/section'
import { EmptyState, Notice } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { DeploymentBadge, HealthBadge } from '@/components/deployments/badges'
import { ReleaseParts } from '@/components/deployments/release-parts'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import {
  DeploymentSchema,
  DetachedSchema,
  type Attention,
  type Deployment,
  type DeploymentSummary,
  type Environment,
  type EnvironmentOverview,
  type WaitingPlan
} from '@/lib/api/schemas'
import { groupChanges, planSentence } from '@/lib/deployments/changes'
import { settingName } from '@/lib/deployments/setting-names'
import { shortSha } from '@/lib/format'
import { may } from '@/lib/permissions'
import { cn } from '@/lib/utils'
import { Sleeping } from './sleeping'
import type { TabName } from './tabs'

const KIND = { release: 'Release', promotion: 'Promotion', rollback: 'Way back to' } as const
function Banner({
  tone,
  title,
  children,
  action
}: {
  tone: 'bad' | 'warn'
  title: string
  children: React.ReactNode
  action: React.ReactNode
}) {
  const Icon = tone === 'bad' ? OctagonX : TriangleAlert
  return (
    <div
      className={cn(
        'flex flex-wrap items-center gap-x-4 gap-y-3 rounded-xl border border-s-4 p-4',
        tone === 'bad' ? 'border-s-destructive' : 'border-s-warning'
      )}
    >
      <Icon className={cn('size-5 shrink-0', tone === 'bad' ? 'text-destructive' : 'text-warning')} aria-hidden />
      <div className="min-w-0 flex-1 basis-64">
        <h2 className="font-medium">{title}</h2>
        <p className="max-w-prose text-sm text-muted-foreground">{children}</p>
      </div>
      {action}
    </div>
  )
}

function State({
  environment: e,
  row,
  waiting
}: {
  environment: Environment
  row: EnvironmentOverview
  waiting: WaitingPlan | null
}) {
  const { health, release } = row
  return (
    <Cells label="State of this environment">
      <Cell
        label="Health"
        detail={
          health.state === 'failing' ? (
            <>
              since <Time at={health.since} />
            </>
          ) : health.checked_at ? (
            <>
              {health.result}, <Time at={health.checked_at} />
            </>
          ) : health.state === 'unwatched' ? (
            'The check from outside is off'
          ) : null
        }
      >
        <HealthBadge health={health} />
      </Cell>
      <Cell label="Release" detail={release ? <Time at={release.at} show="exact" /> : null}>
        {release ? (
          <Link
            href={`/projects/${e.project_id}/deployments/${release.deployment_id}`}
            className="font-mono underline-offset-4 hover:underline"
          >
            {shortSha(release.commit_sha)}
          </Link>
        ) : (
          'None yet'
        )}
      </Cell>
      <Cell label="Released by">{release ? <Person actor={release.by} /> : '—'}</Cell>
      <Cell
        label="Price a month"
        detail={
          e.server_id ? null : (
            <>
              budget <Money usd={e.settings.monthly_budget_usd} />
            </>
          )
        }
      >
        {e.server_id ? 'Your server' : <Money usd={row.monthly_usd} />}
      </Cell>
      <Cell label="Waits for approval" detail={waiting ? <Time at={waiting.created_at} /> : null}>
        {waiting ? 'One plan' : 'Nothing'}
      </Cell>
      <Cell label="Open to">{e.settings.access === 'public' ? 'Everybody' : 'Only listed addresses'}</Cell>
    </Cells>
  )
}

/** Destroy the infrastructure, or remove an environment that has none. */
function End({ environment: e }: { environment: Environment }) {
  const router = useRouter()
  const go = useGo()

  async function destroy() {
    const result = await apiFetch(`/environments/${e.id}/destroy`, DeploymentSchema, {
      method: 'POST',
      body: { confirm: e.name }
    })
    if (!result.ok) return result.message
    go(`/projects/${e.project_id}/deployments/${result.data.id}`)
  }
  async function detach() {
    const result = await apiFetch(`/environments/${e.id}/detach`, DetachedSchema, { method: 'POST', body: { name: e.name } })
    if (!result.ok) return result.message
    go(`/projects/${e.project_id}/environments#detached`)
    router.refresh()
  }
  async function remove() {
    const result = await apiFetch(`/environments/${e.id}`, z.unknown(), { method: 'DELETE' })
    if (!result.ok) return result.message
    go(`/projects/${e.project_id}/environments`)
    router.refresh()
  }

  const kept = e.settings.database.final_snapshot
    ? 'A last copy of the database is kept.'
    : 'The database is deleted without a last copy; under “Size and access” you can keep one.'
  return (
    <Section id="end" title={e.has_infrastructure ? `Destroy ${e.name}` : `Remove ${e.name}`}>
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border p-4">
        <p className="max-w-prose min-w-0 flex-1 basis-72 text-sm text-muted-foreground">
          {!e.has_infrastructure
            ? 'Nothing of this environment runs. Removing it keeps its deployments in the history and deletes its secrets.'
            : e.protected
              ? 'This environment is protected. An owner can lift the protection under “Size and access”.'
              : 'Destroying deletes everything this environment has, and then proves that nothing is left.'}
        </p>
        {e.has_infrastructure ? (
          <ConfirmAction
            strength="type"
            phrase={e.name}
            title={`Destroy ${e.name}?`}
            consequences={
              <>
                <p>
                  The application stops, and everything this environment has in {e.server_id ? 'your server' : 'your AWS account'}{' '}
                  is deleted, with its database and secrets. This cannot be undone.
                </p>
                <p className="font-medium text-foreground">{kept}</p>
              </>
            }
            confirm="Destroy environment"
            working="Starting…"
            onConfirm={destroy}
          >
            <Button variant="destructive" disabled={e.protected}>
              Destroy environment…
            </Button>
          </ConfirmAction>
        ) : (
          <ConfirmAction
            strength="ask"
            title={`Remove ${e.name}?`}
            consequences={<p>Its variables and secrets are deleted. Its deployments stay in the history.</p>}
            confirm="Remove environment"
            working="Removing…"
            onConfirm={remove}
          >
            <Button variant="outline">Remove environment…</Button>
          </ConfirmAction>
        )}
      </div>
      {e.has_infrastructure && !e.preview ? (
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border p-4">
          <p className="max-w-prose min-w-0 flex-1 basis-72 text-sm text-muted-foreground">
            Or detach it: everything goes on running, and CloudPilot no longer looks after it. There are no more deployments,
            alerts or costs for it here.{e.protected ? ' It is protected, so only an owner can do that.' : ''}
          </p>
          <ConfirmAction
            strength="type"
            phrase={e.name}
            title={`Detach ${e.name}?`}
            consequences={
              <>
                <p>
                  Nothing in {e.server_id ? 'your server' : 'your AWS account'} changes, and nobody who uses the application
                  notices. From then on you look after it yourself.
                </p>
                <p>You can attach it again as long as its {e.server_id ? 'server' : 'AWS account'} is connected.</p>
              </>
            }
            confirm="Detach environment"
            working="Detaching…"
            onConfirm={detach}
          >
            <Button variant="outline">Detach environment…</Button>
          </ConfirmAction>
        </div>
      ) : null}
    </Section>
  )
}

export function OverviewPanel({
  environment: e,
  row,
  waiting,
  attention,
  live,
  pendingVariables,
  deployments,
  open
}: {
  environment: Environment
  row: EnvironmentOverview | null
  waiting: WaitingPlan | null
  attention: Attention[]
  live: Deployment | null
  pendingVariables: boolean
  deployments: DeploymentSummary[]
  /** another part of this page */
  open: (tab: TabName) => void
}) {
  const changed = [pendingVariables ? 'variables' : null, ...new Set(e.pending_settings.map(settingName))].filter(Boolean)
  const path = `/projects/${e.project_id}`
  return (
    <div className="space-y-8">
      {e.power === 'ON' ? null : <Sleeping environment={e} />}
      {row ? <State environment={e} row={row} waiting={waiting} /> : null}
      {waiting || attention.length || (changed.length && !e.preview) ? (
        <div className="space-y-3">
          {waiting ? (
            <Banner
              tone="warn"
              title={`Release ${shortSha(waiting.commit_sha)} waits for a decision`}
              action={
                <Button asChild>
                  <Link href={`${path}/deployments/${waiting.id}`}>Read the plan</Link>
                </Button>
              }
            >
              {planSentence(groupChanges(waiting.plan_summary?.resources ?? [], waiting.access))}
            </Banner>
          ) : null}
          {attention.map((item) => (
            <Banner
              key={item.kind + item.since + item.text}
              tone={item.kind === 'silent' ? 'warn' : 'bad'}
              title={
                item.kind === 'alert'
                  ? item.text
                  : item.kind === 'failed'
                    ? 'The last deployment did not work'
                    : 'The server is silent'
              }
              action={
                item.kind === 'failed' ? (
                  <Button asChild variant="outline">
                    <Link href={`${path}/deployments/${item.deployment_id}`}>See what happened</Link>
                  </Button>
                ) : item.kind === 'alert' ? (
                  <Button variant="outline" onClick={() => open('logs')}>
                    Look at the logs
                  </Button>
                ) : (
                  <Button asChild variant="outline">
                    <Link href="/servers">Look at the server</Link>
                  </Button>
                )
              }
            >
              {item.kind === 'alert' ? null : `${item.text} `}Since <Time at={item.since} />.
            </Banner>
          ))}
          {changed.length && !e.preview ? (
            <Notice tone="warning" title="Changes wait for a release">
              Changed since the running release: {changed.join(', ')}. The next release applies them.
            </Notice>
          ) : null}
        </div>
      ) : null}

      {live ? (
        <Section id="services" title="What runs">
          <ReleaseParts deployment={live} />
        </Section>
      ) : null}

      <Section
        id="history"
        title="Releases"
        aside={
          <Link href={`${path}/deployments`} className="underline underline-offset-4">
            All deployments of this project
          </Link>
        }
      >
        <DataTable
          caption="Releases of this environment"
          rows={deployments.slice(0, 10)}
          rowKey={(d) => d.id}
          sort={{ id: 'when', down: true }}
          empty={<EmptyState title="No release yet">You see every change and its price before anything is created.</EmptyState>}
          columns={[
            {
              id: 'what',
              header: 'Release',
              lead: true,
              cell: (d) => (
                <Link
                  href={`${path}/deployments/${d.id}`}
                  className="inline-flex min-h-6 items-center gap-1.5 font-medium underline-offset-4 hover:underline"
                >
                  {KIND[d.kind]}{' '}
                  <code dir="ltr" className="font-mono text-[0.8125rem] font-normal">
                    {shortSha(d.commit_sha)}
                  </code>
                </Link>
              )
            },
            { id: 'state', header: 'State', cell: (d) => <DeploymentBadge status={d.status} moving={!d.terminal} /> },
            { id: 'who', header: 'Who', cell: (d) => <Person actor={d.requested_by} /> },
            { id: 'when', header: 'When', by: (d) => d.created_at, cell: (d) => <Time at={d.created_at} show="both" /> }
          ]}
        />
      </Section>
      {may(e, 'environments') && !e.preview ? <End environment={e} /> : null}
    </div>
  )
}
