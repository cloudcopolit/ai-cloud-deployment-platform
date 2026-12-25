'use client'

import Link from 'next/link'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState, Notice } from '@/components/app/states'
import { formatUsd } from '@/lib/format'
import type { Schemas } from '~/lib/api'
import { useNow } from '~/lib/live'
import { age, count, words } from '~/lib/text'
import { Cell, Figure, Figures, Section, Table } from './table'
import { Time } from './time'

export function OverviewNow({ initial }: { initial: Schemas['Overview'] }) {
  const { now, failure } = useNow('/overview', initial)
  const most = Math.max(...now.funnel.map((step) => step.teams), 1)
  return (
    <>
      <PageHeader
        title="Overview"
        description={
          <>
            What waits, what fails, and how far customers come. Activity logs were sealed{' '}
            <Time at={now.sealed_at} none="never yet" />.
          </>
        }
      />
      {failure ? <ErrorState failure={failure} /> : null}
      {now.switched_off.length ? (
        <Notice tone="warning" title={`Turned off: ${now.switched_off.map(words).join(', ')}`}>
          Customers read a message when they ask for it.{' '}
          <Link href="/switches" className="underline">
            See the switches
          </Link>
        </Notice>
      ) : null}
      <Figures label="Now">
        <Figure
          name="Customers"
          value={count.format(now.teams)}
          note={`${now.new_teams_7_days} new and ${now.active_teams_7_days} active in 7 days`}
        />
        <Figure
          name="Live environments"
          value={count.format(now.live_environments)}
          note={`${formatUsd(now.managed_monthly_usd)} a month at AWS, as estimated`}
        />
        <Figure
          name="Deployments in 24 hours"
          value={count.format(now.deployments_24h)}
          note={now.failed_24h ? `${now.failed_24h} failed` : 'None failed'}
        />
        <Figure
          name="Servers of customers"
          value={count.format(now.servers_online)}
          note={now.servers_offline ? `${now.servers_offline} more do not answer` : 'None is silent'}
        />
      </Figures>
      <Section title="Queues">
        <Table
          label="Queues"
          head={['Queue', '#Waiting', '#Longest wait', '#Running', '#No sign of life']}
          empty="There are no queues."
        >
          {now.queues.map((queue) => (
            <tr key={queue.name}>
              <Cell className="font-medium">{queue.name}</Cell>
              <Cell number>{queue.waiting}</Cell>
              <Cell number>{queue.oldest_waiting_s === null ? '—' : age(queue.oldest_waiting_s)}</Cell>
              <Cell number>{queue.running}</Cell>
              <Cell number className={queue.stuck ? 'font-semibold text-destructive' : ''}>
                {queue.stuck}
              </Cell>
            </tr>
          ))}
        </Table>
      </Section>
      <Section title="How far customers come">
        <ol className="space-y-2 rounded-xl border p-4">
          {now.funnel.map((step) => (
            <li key={step.name} className="grid grid-cols-[minmax(9rem,14rem)_1fr_3rem] items-center gap-3 text-sm">
              <span>{step.name}</span>
              <span className="h-1.5 rounded-full bg-muted" aria-hidden>
                <span
                  className="block h-1.5 rounded-full bg-foreground/70"
                  style={{ width: `${Math.round((step.teams / most) * 100)}%` }}
                />
              </span>
              <span className="text-end tabular-nums">{count.format(step.teams)}</span>
            </li>
          ))}
        </ol>
      </Section>
    </>
  )
}
