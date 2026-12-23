'use client'

import Link from 'next/link'
import { useState } from 'react'
import { OctagonX, Plus, TriangleAlert } from 'lucide-react'

import { DataTable, type Column } from '@/components/app/data-table'
import { Money, MoneyChange } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { SearchField } from '@/components/app/search-field'
import { EmptyState, ErrorState } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Time } from '@/components/app/time'
import { DeploymentBadge, EnvironmentBadge } from '@/components/deployments/badges'
import { ChangeCounts } from '@/components/deployments/plan-changes'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { countChanges, groupChanges, planSentence } from '@/lib/deployments/changes'
import { shortSha } from '@/lib/format'
import { HealthBadge, Section } from '../../_components/parts'
import { attention, facts, history, overview, plan } from '../../_data/examples'
import type { EnvironmentOverview } from '../../_data/proposed'

const WORST = ['failing', 'nothing_runs', 'unwatched', 'healthy']
const needsLook = (row: EnvironmentOverview) =>
  row.health.state === 'failing' || row.open_alerts > 0 || row.waiting > 0 || row.environment.latest_deployment_status === 'FAILED'

const COLUMNS: Column<EnvironmentOverview>[] = [
  {
    id: 'environment',
    header: 'Environment',
    lead: true,
    by: (row) => `${row.project.name} ${row.environment.name}`,
    cell: (row) => (
      <Link href={`/design/environment${row.health.state === 'failing' ? '/failing' : ''}`} className="group inline-flex min-h-6 items-center gap-2 font-medium flex-wrap">
        <span className="whitespace-nowrap underline-offset-4 group-hover:underline">{row.project.name}</span>
        <EnvironmentBadge name={row.environment.name} size={row.environment.size} />
      </Link>
    )
  },
  {
    id: 'health',
    header: 'Health',
    by: (row) => WORST.indexOf(row.health.state),
    cell: (row) => (
      <span data-needs-api className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
        <HealthBadge health={row.health} />
        {row.health.state === 'failing' ? <span className="text-xs text-muted-foreground">since <Time at={row.health.since} /></span> : null}
        {row.health.latency_ms ? <span className="text-xs text-muted-foreground tabular-nums">{row.health.latency_ms} ms</span> : null}
      </span>
    )
  },
  {
    id: 'release',
    header: 'Release',
    cell: (row) =>
      row.release ? (
        <span data-needs-api className="flex flex-wrap items-center gap-x-2">
          <code dir="ltr" className="font-mono text-[0.8125rem]">{shortSha(row.release.commit_sha)}</code>
          <Person actor={row.release.by} className="text-muted-foreground" />
        </span>
      ) : (
        <span className="text-muted-foreground">Never released</span>
      )
  },
  { id: 'changed', header: 'Last change', by: (row) => row.release?.at ?? '', cell: (row) => <Time at={row.release?.at ?? null} /> },
  {
    id: 'waiting',
    header: 'Open',
    by: (row) => -(row.waiting + row.open_alerts),
    cell: (row) => (
      <span className="flex flex-wrap gap-1.5">
        {row.waiting ? <StatusBadge tone="warn" label="Plan waits" /> : null}
        {row.open_alerts ? <StatusBadge tone="bad" label={`${row.open_alerts} alert`} /> : null}
        {row.waiting + row.open_alerts === 0 ? <span className="text-muted-foreground">—</span> : null}
      </span>
    )
  },
  { id: 'price', header: 'Price a month', align: 'end', by: (row) => row.monthly_usd ?? 0, cell: (row) => <span data-needs-api><Money usd={row.monthly_usd} /></span> }
]

function Waiting() {
  const changes = groupChanges(plan.plan_summary?.resources ?? [], plan.access)
  return (
    <Section id="waiting" title="Waits for your decision">
      <article className="grid gap-4 rounded-xl border border-border-strong p-4 lg:grid-cols-[minmax(0,1fr)_17rem_auto] lg:items-center">
        <div className="min-w-0 space-y-1.5">
          <h3 className="flex flex-wrap items-center gap-2 font-medium">
            Bookshop <EnvironmentBadge name="production" size="production" />
            <span className="font-normal text-muted-foreground">
              release <code dir="ltr" className="font-mono text-[0.8125rem]">{shortSha(plan.commit_sha)}</code>
            </span>
          </h3>
          <p>{planSentence(changes)}</p>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
            <Person actor={facts.requested_by} />
            <Time at={plan.created_at} />
            <span>
              <MoneyChange usd={plan.cost_estimate?.monthly_change ?? 0} /> a month
            </span>
          </p>
        </div>
        <ChangeCounts counts={countChanges(changes)} />
        <Button asChild size="lg">
          <Link href="/design/plan">Read the plan</Link>
        </Button>
      </article>
    </Section>
  )
}

function Attention() {
  return (
    <Section id="attention" title="Needs attention">
      <ul className="divide-y overflow-hidden rounded-xl border">
        {attention.map((item) => {
          const Icon = item.tone === 'bad' ? OctagonX : TriangleAlert
          return (
            <li key={item.id} data-needs-api className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-3 gap-y-2 p-4 sm:grid-cols-[1.25rem_minmax(0,1fr)_auto]">
              <Icon className={item.tone === 'bad' ? 'mt-0.5 size-5 text-destructive' : 'mt-0.5 size-5 text-warning'} aria-hidden />
              <div className="min-w-0 space-y-1">
                <h3 className="flex flex-wrap items-center gap-x-2 gap-y-1 font-medium">
                  {item.title}
                  <span className="font-normal text-muted-foreground">{item.project_name}</span>
                  <EnvironmentBadge {...item.environment} />
                </h3>
                <p className="text-sm break-words text-muted-foreground">
                  {item.text} Since <Time at={item.since} />.
                </p>
              </div>
              <Button asChild variant="outline" className="max-sm:col-start-2 max-sm:w-fit">
                <Link href="/design/environment/failing">
                  Look at it<span className="sr-only">: {item.title}, {item.project_name}</span>
                </Link>
              </Button>
            </li>
          )
        })}
      </ul>
    </Section>
  )
}

function Environments({ rows }: { rows: EnvironmentOverview[] }) {
  const [filter, setFilter] = useState('')
  const [only, setOnly] = useState('')
  const shown = rows.filter(
    (row) =>
      `${row.project.name} ${row.environment.name}`.toLowerCase().includes(filter.trim().toLowerCase()) &&
      (!only || (only === 'look' ? needsLook(row) : row.environment.size === only))
  )
  const total = shown.reduce((sum, row) => sum + (row.monthly_usd ?? 0), 0)
  return (
    <Section id="environments" title="Environments" aside={<><Money usd={total} per="month" />, paid to AWS</>}>
      <div className="flex flex-wrap items-center gap-2">
        <SearchField
          kind="filter"
          noun="environments"
          value={filter}
          onChange={setFilter}
          status={shown.length === rows.length ? undefined : `${shown.length} of ${rows.length}`}
          className="max-sm:w-full"
        />
        <Select aria-label="Show" value={only} onChange={(event) => setOnly(event.target.value)} className="w-auto max-sm:w-full">
          <option value="">All environments</option>
          <option value="look">Needs a look</option>
          <option value="production">Production</option>
          <option value="staging">Staging</option>
          <option value="development">Development</option>
        </Select>
      </div>
      <DataTable
        caption="Environments of this team"
        columns={COLUMNS}
        rows={shown}
        rowKey={(row) => row.environment.id}
        wide
        sort={{ id: 'health' }}
        empty={
          <EmptyState title="No environment matches" action={<Button variant="outline" onClick={() => { setFilter(''); setOnly('') }}>Show all</Button>}>
            {rows.length} environments are hidden by the filter.
          </EmptyState>
        }
      />
    </Section>
  )
}

function Recent() {
  return (
    <Section id="recent" title="Recent changes">
      <ol className="divide-y rounded-xl border">
        {history.map((d) => (
          <li key={d.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 text-sm">
            <span className="w-28 text-muted-foreground"><Time at={d.created_at} /></span>
            <span className="min-w-0 flex-1 basis-60">
              Bookshop, {d.environment.name}: {d.kind} <code dir="ltr" className="font-mono text-[0.8125rem]">{shortSha(d.commit_sha)}</code>
            </span>
            <span data-needs-api className="basis-56"><Person actor={d.by} className="text-muted-foreground" /></span>
            <span className="min-w-36"><DeploymentBadge status={d.status} /></span>
          </li>
        ))}
      </ol>
    </Section>
  )
}

function Loading() {
  return (
    <div role="status" className="space-y-8">
      <span className="sr-only">Loading the overview</span>
      <Skeleton className="h-32 rounded-xl" />
      <div className="space-y-3">
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-64 rounded-xl" />
      </div>
    </div>
  )
}

const SENTENCE: Record<string, string> = {
  '': 'One plan waits for your decision and two environments need attention.',
  calm: 'Nothing waits for you. All watched environments answer.'
}

export function OverviewView({ state }: { state: string }) {
  const calm = overview.filter((row) => !needsLook(row) || row.waiting).map((row) => ({ ...row, waiting: 0 }))
  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold">Overview</h1>
          {SENTENCE[state] ? <p className="text-base text-muted-foreground">{SENTENCE[state]}</p> : null}
        </div>
        {state === 'empty' || state === 'error' ? null : (
          <Button variant="outline">
            <Plus aria-hidden /> New project
          </Button>
        )}
      </div>
      {state === 'loading' ? <Loading /> : null}
      {state === 'error' ? (
        <ErrorState
          failure={{ ok: false, kind: 'offline', status: 0, code: 'API_UNREACHABLE', message: 'CloudPilot does not answer. Your applications go on running: they do not depend on it.' }}
          action={<Button variant="outline">Try again</Button>}
        />
      ) : null}
      {state === 'empty' ? (
        <EmptyState title="Connect your first repository" action={<Button size="lg">Choose a repository</Button>}>
          CloudPilot reads the code, proposes how to run it and shows the price. Nothing is created before you approve a plan.
        </EmptyState>
      ) : null}
      {state === '' ? (
        <>
          <Waiting />
          <Attention />
        </>
      ) : null}
      {state === '' || state === 'calm' ? (
        <>
          <Environments rows={state === 'calm' ? calm : overview} />
          <Recent />
        </>
      ) : null}
    </>
  )
}
