'use client'

import Link from '@/components/app/link'
import { useState } from 'react'

import { DataTable, type Column } from '@/components/app/data-table'
import { Money } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { SearchField } from '@/components/app/search-field'
import { Section } from '@/components/app/section'
import { EmptyState } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { Time } from '@/components/app/time'
import { Written } from '@/components/app/written'
import { DeploymentBadge, EnvironmentBadge, HealthBadge } from '@/components/deployments/badges'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import type { EnvironmentOverview } from '@/lib/api/schemas'
import { shortSha } from '@/lib/format'
import type { Plain, Say } from '@/lib/text/say'
import { useText } from '#text'

const WORST = ['failing', 'nothing_runs', 'unwatched', 'asleep', 'healthy']
const needsLook = (row: EnvironmentOverview) =>
  row.health.state === 'failing' || row.open_alerts > 0 || row.open_deployment_status === 'AWAITING_APPROVAL'

const columns = (t: Say, oneProject: boolean): Column<EnvironmentOverview>[] => [
  {
    id: 'environment',
    header: t('Environment'),
    lead: true,
    by: (row) => `${row.project_name} ${row.environment.name}`,
    cell: (row) => (
      <Link
        href={`/projects/${row.project_id}/environments/${row.environment.id}`}
        className="group inline-flex min-h-6 items-center gap-2 font-medium"
      >
        {oneProject ? null : <bdi className="break-words underline-offset-4 group-hover:underline">{row.project_name}</bdi>}
        <EnvironmentBadge name={row.environment.name} size={row.environment.size} />
      </Link>
    )
  },
  {
    id: 'health',
    header: t('Health'),
    by: (row) => WORST.indexOf(row.health.state),
    cell: ({ health }) => (
      <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
        <HealthBadge health={health} />
        {health.state === 'failing' ? (
          <span className="text-xs text-muted-foreground">{t.rich('since {time}', { time: <Time at={health.since} /> })}</span>
        ) : null}
        {health.state === 'healthy' && health.result ? (
          <Written text={health.result} className="text-xs text-muted-foreground tabular-nums" />
        ) : null}
      </span>
    )
  },
  {
    id: 'release',
    header: t('Release'),
    cell: (row) =>
      row.release ? (
        <span className="flex flex-wrap items-center gap-x-2">
          <code dir="ltr" className="font-mono text-[0.8125rem]">
            {shortSha(row.release.commit_sha)}
          </code>
          <Person actor={row.release.by} className="text-muted-foreground" />
        </span>
      ) : (
        <span className="text-muted-foreground">{row.removed_at ? t('Removed') : t('Never released')}</span>
      )
  },
  {
    id: 'changed',
    header: t('Last change'),
    by: (row) => row.release?.at ?? row.removed_at ?? '',
    cell: (row) => <Time at={row.release?.at ?? row.removed_at} />
  },
  {
    id: 'open',
    header: t('Open'),
    by: (row) => -(row.open_alerts + (row.open_deployment_status ? 1 : 0)),
    cell: (row) => (
      <span className="flex flex-wrap gap-1.5">
        {row.open_deployment_status ? (
          <DeploymentBadge status={row.open_deployment_status} moving={row.open_deployment_status !== 'AWAITING_APPROVAL'} />
        ) : null}
        {row.open_alerts ? (
          <StatusBadge
            tone="bad"
            label={row.open_alerts === 1 ? t('1 alert') : t('{count} alerts', { count: row.open_alerts })}
          />
        ) : null}
        {row.open_deployment_status || row.open_alerts ? null : <span className="text-muted-foreground">—</span>}
      </span>
    )
  },
  {
    id: 'price',
    header: t('Price a month'),
    align: 'end',
    by: (row) => row.monthly_usd ?? 0,
    cell: (row) =>
      row.on === 'server' ? <span className="text-muted-foreground">{t('your server')}</span> : <Money usd={row.monthly_usd} />
  }
]

/** `oneProject`: the page is about one project already, so its name is not said in every row. */
export function EnvironmentsTable({
  rows,
  title = 'Environments',
  oneProject = false
}: {
  rows: EnvironmentOverview[]
  title?: Plain
  oneProject?: boolean
}) {
  const t = useText()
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
      title={t(title)}
      aside={total ? <>{t.rich('{amount}, paid to AWS', { amount: <Money usd={total} per="month" /> })}</> : null}
    >
      {rows.length > 4 ? (
        <div className="flex flex-wrap items-center gap-2">
          <SearchField
            label={t('Filter environments')}
            value={filter}
            onChange={setFilter}
            status={shown.length === rows.length ? undefined : t('{shown} of {all}', { shown: shown.length, all: rows.length })}
            className="max-sm:w-full"
          />
          <Select
            aria-label={t('Show')}
            value={only}
            onChange={(event) => setOnly(event.target.value)}
            className="w-auto max-sm:w-full"
          >
            <option value="">{t('All environments')}</option>
            <option value="look">{t('Needs a look')}</option>
            <option value="production">{t('Production')}</option>
            <option value="staging">{t('Staging')}</option>
            <option value="development">{t('Development')}</option>
          </Select>
        </div>
      ) : null}
      <DataTable
        caption={t('Environments')}
        columns={columns(t, oneProject)}
        rows={shown}
        rowKey={(row) => row.environment.id}
        wide
        moves
        sort={{ id: 'health' }}
        empty={
          <EmptyState
            title={t('No environment matches')}
            action={
              <Button
                variant="outline"
                onClick={() => {
                  setFilter('')
                  setOnly('')
                }}
              >
                {t('Show all')}
              </Button>
            }
          >
            {t('The filter hides {count} environments.', { count: rows.length })}
          </EmptyState>
        }
      />
    </Section>
  )
}
