'use client'

import Link from 'next/link'
import { useState } from 'react'

import { DataTable, type Column } from '@/components/app/data-table'
import { Money } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { SearchField } from '@/components/app/search-field'
import { Section } from '@/components/app/section'
import { EmptyState } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Time } from '@/components/app/time'
import { DeploymentBadge, EnvironmentBadge, HealthBadge } from '@/components/deployments/badges'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import type { EnvironmentOverview } from '@/lib/api/schemas'
import { shortSha } from '@/lib/format'

const WORST = ['failing', 'nothing_runs', 'unwatched', 'asleep', 'healthy']
const needsLook = (row: EnvironmentOverview) =>
  row.health.state === 'failing' || row.open_alerts > 0 || row.open_deployment_status === 'AWAITING_APPROVAL'

const columns = (oneProject: boolean): Column<EnvironmentOverview>[] => [
  {
    id: 'environment',
    header: 'Environment',
    lead: true,
    by: (row) => `${row.project_name} ${row.environment.name}`,
    cell: (row) => (
      <Link
        href={`/projects/${row.project_id}/environments/${row.environment.id}`}
        className="group inline-flex min-h-6 items-center gap-2 font-medium"
      >
        {oneProject ? null : <span className="break-words underline-offset-4 group-hover:underline">{row.project_name}</span>}
        <EnvironmentBadge name={row.environment.name} size={row.environment.size} />
      </Link>
    )
  },
  {
    id: 'health',
    header: 'Health',
    by: (row) => WORST.indexOf(row.health.state),
    cell: ({ health }) => (
      <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
        <HealthBadge health={health} />
        {health.state === 'failing' ? (
          <span className="text-xs text-muted-foreground">
            since <Time at={health.since} />
          </span>
        ) : null}
        {health.state === 'healthy' && health.result ? (
          <span className="text-xs text-muted-foreground tabular-nums">{health.result}</span>
        ) : null}
      </span>
    )
  },
  {
    id: 'release',
    header: 'Release',
    cell: (row) =>
      row.release ? (
        <span className="flex flex-wrap items-center gap-x-2">
          <code dir="ltr" className="font-mono text-[0.8125rem]">
            {shortSha(row.release.commit_sha)}
          </code>
          <Person actor={row.release.by} className="text-muted-foreground" />
        </span>
      ) : (
        <span className="text-muted-foreground">{row.removed_at ? 'Removed' : 'Never released'}</span>
      )
  },
  {
    id: 'changed',
    header: 'Last change',
    by: (row) => row.release?.at ?? row.removed_at ?? '',
    cell: (row) => <Time at={row.release?.at ?? row.removed_at} />
  },
  {
    id: 'open',
    header: 'Open',
    by: (row) => -(row.open_alerts + (row.open_deployment_status ? 1 : 0)),
    cell: (row) => (
      <span className="flex flex-wrap gap-1.5">
        {row.open_deployment_status ? (
          <DeploymentBadge status={row.open_deployment_status} moving={row.open_deployment_status !== 'AWAITING_APPROVAL'} />
        ) : null}
        {row.open_alerts ? (
          <StatusBadge tone="bad" label={row.open_alerts === 1 ? '1 alert' : `${row.open_alerts} alerts`} />
        ) : null}
        {row.open_deployment_status || row.open_alerts ? null : <span className="text-muted-foreground">—</span>}
      </span>
    )
  },
  {
    id: 'price',
    header: 'Price a month',
    align: 'end',
    by: (row) => row.monthly_usd ?? 0,
    cell: (row) =>
      row.on === 'server' ? <span className="text-muted-foreground">your server</span> : <Money usd={row.monthly_usd} />
  }
]

/** `oneProject`: the page is about one project already, so its name is not said in every row. */
export function EnvironmentsTable({
  rows,
  title = 'Environments',
  oneProject = false
}: {
  rows: EnvironmentOverview[]
  title?: string
  oneProject?: boolean
}) {
  const [filter, setFilter] = useState('')
  const [only, setOnly] = useState('')
  if (!rows.length) return null
  const shown = rows.filter(
    (row) =>
      `${row.project_name} ${row.environment.name}`.toLowerCase().includes(filter.trim().toLowerCase()) &&
      (!only || (only === 'look' ? needsLook(row) : row.environment.size === only))
  )
  const total = shown.reduce((sum, row) => sum + (row.monthly_usd ?? 0), 0)
  return (
    <Section
      id="environments"
      title={title}
      aside={
        total ? (
          <>
            <Money usd={total} per="month" />, paid to AWS
          </>
        ) : null
      }
    >
      {rows.length > 4 ? (
        <div className="flex flex-wrap items-center gap-2">
          <SearchField
            kind="filter"
            noun="environments"
            value={filter}
            onChange={setFilter}
            status={shown.length === rows.length ? undefined : `${shown.length} of ${rows.length}`}
            className="max-sm:w-full"
          />
          <Select
            aria-label="Show"
            value={only}
            onChange={(event) => setOnly(event.target.value)}
            className="w-auto max-sm:w-full"
          >
            <option value="">All environments</option>
            <option value="look">Needs a look</option>
            <option value="production">Production</option>
            <option value="staging">Staging</option>
            <option value="development">Development</option>
          </Select>
        </div>
      ) : null}
      <DataTable
        caption="Environments"
        columns={columns(oneProject)}
        rows={shown}
        rowKey={(row) => row.environment.id}
        wide
        moves
        sort={{ id: 'health' }}
        empty={
          <EmptyState
            title="No environment matches"
            action={
              <Button
                variant="outline"
                onClick={() => {
                  setFilter('')
                  setOnly('')
                }}
              >
                Show all
              </Button>
            }
          >
            {rows.length} environments are hidden by the filter.
          </EmptyState>
        }
      />
    </Section>
  )
}
