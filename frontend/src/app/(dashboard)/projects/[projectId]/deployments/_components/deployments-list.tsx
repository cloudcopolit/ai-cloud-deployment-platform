'use client'

import Link from '@/components/app/link'
import { useState } from 'react'

import { DataTable, type Column } from '@/components/app/data-table'
import { Money } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { EmptyState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { DeploymentBadge, EnvironmentBadge } from '@/components/deployments/badges'
import { Select } from '@/components/ui/select'
import type { DeploymentSummary } from '@/lib/api/schemas'
import { filterDeployments } from '@/lib/deployments/helpers'
import { shortSha } from '@/lib/format'

const KIND = { release: 'Release', promotion: 'Promotion', rollback: 'Way back to' } as const

const COLUMNS: Column<DeploymentSummary>[] = [
  {
    id: 'what',
    header: 'Release',
    lead: true,
    cell: (d) => (
      <Link
        href={`/projects/${d.project_id}/deployments/${d.id}`}
        className="inline-flex min-h-6 items-center gap-1.5 font-medium underline-offset-4 hover:underline"
      >
        {KIND[d.kind]}{' '}
        <code dir="ltr" className="font-mono text-[0.8125rem] font-normal">
          {shortSha(d.commit_sha)}
        </code>
      </Link>
    )
  },
  {
    id: 'where',
    header: 'Environment',
    by: (d) => d.environment.name,
    cell: (d) => <EnvironmentBadge name={d.environment.name} size={d.environment.size} />
  },
  {
    id: 'state',
    header: 'State',
    by: (d) => d.status,
    cell: (d) => (
      <span className="space-y-1">
        <DeploymentBadge status={d.status} moving={!d.terminal} />
        {d.error_message ? (
          <span className="line-clamp-2 block max-w-72 text-xs text-muted-foreground">{d.error_message}</span>
        ) : null}
      </span>
    )
  },
  { id: 'who', header: 'Who', cell: (d) => <Person actor={d.requested_by} /> },
  { id: 'when', header: 'When', by: (d) => d.created_at, cell: (d) => <Time at={d.created_at} show="both" /> },
  { id: 'price', header: 'Price a month', align: 'end', cell: (d) => <Money usd={d.monthly_cost_usd} /> }
]

export function DeploymentsList({ deployments }: { deployments: DeploymentSummary[] }) {
  const [filter, setFilter] = useState('all')
  const places = [...new Map(deployments.map((d) => [d.environment.id, d.environment.name]))]
  const shown = filterDeployments(deployments, filter)
  if (!deployments.length)
    return (
      <EmptyState title="Nothing was deployed yet">Open a design of this project and choose “Deploy this design”.</EmptyState>
    )
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <Select
          aria-label="Show"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
          className="w-auto max-sm:w-full"
        >
          <option value="all">All deployments</option>
          {places.map(([id, name]) => (
            <option key={id} value={id}>
              Only {name}
            </option>
          ))}
          <option value="failed">Only what went wrong</option>
        </Select>
        <span role="status" className="text-xs text-muted-foreground">
          {shown.length === deployments.length ? '' : `${shown.length} of ${deployments.length}`}
        </span>
      </div>
      <DataTable
        caption="Deployments of this project"
        columns={COLUMNS}
        rows={shown}
        rowKey={(d) => d.id}
        wide
        sort={{ id: 'when', down: true }}
        empty={<EmptyState title="No deployment matches this choice" />}
      />
    </div>
  )
}
