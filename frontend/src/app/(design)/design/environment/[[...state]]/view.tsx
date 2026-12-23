'use client'

import Link from 'next/link'
import { useState } from 'react'
import { ExternalLink, OctagonX, TriangleAlert } from 'lucide-react'

import { Cell, Cells } from '@/components/app/cells'
import { CopyButton } from '@/components/app/copy-button'
import { DataTable } from '@/components/app/data-table'
import { Money } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { EmptyState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { DeploymentBadge, EnvironmentBadge } from '@/components/deployments/badges'
import { LineChart } from '@/components/observe/line-chart'
import { LogView } from '@/components/observe/log-view'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { groupChanges, planSentence } from '@/lib/deployments/changes'
import { formatMemory, shortSha } from '@/lib/format'
import { looksLikeTrouble } from '@/lib/observe/logs'
import { HealthBadge, ProductionBand, Section } from '../../_components/parts'
import { NOW, attention, facts, history, logs, metrics, overview, plan, production } from '../../_data/examples'

const KIND = { release: 'Release', promotion: 'Promotion', rollback: 'Rollback' } as const
const TABS = ['Overview', 'Logs', 'Metrics', 'New code', 'Variables', 'Settings'] as const

function Banner({ tone, title, children, action }: { tone: 'bad' | 'warn'; title: string; children: React.ReactNode; action: React.ReactNode }) {
  const Icon = tone === 'bad' ? OctagonX : TriangleAlert
  return (
    <div className={`flex flex-wrap items-center gap-x-4 gap-y-3 rounded-xl border border-s-4 p-4 ${tone === 'bad' ? 'border-s-destructive' : 'border-s-warning'}`}>
      <Icon className={`size-5 shrink-0 ${tone === 'bad' ? 'text-destructive' : 'text-warning'}`} aria-hidden />
      <div className="min-w-0 flex-1 basis-64">
        <h2 className="font-medium">{title}</h2>
        <p className="text-sm text-muted-foreground">{children}</p>
      </div>
      {action}
    </div>
  )
}

function Charts() {
  const [moment, setMoment] = useState<number | null>(null)
  const to = Date.parse(NOW)
  return (
    <div className="grid gap-x-8 gap-y-6 md:grid-cols-3">
      {metrics.slice(0, 3).map((series) => (
        <LineChart key={series.name} series={series} of="Visitors" from={to - 6 * 3_600_000} to={to} stepS={300} moment={moment} onMoment={setMoment} />
      ))}
    </div>
  )
}

export function EnvironmentView({ state }: { state: string }) {
  if (state === 'loading')
    return (
      <div role="status" className="space-y-6">
        <span className="sr-only">Loading the environment</span>
        <Skeleton className="h-9 w-72" />
        <Skeleton className="h-28 rounded-xl" />
        <Skeleton className="h-64 rounded-xl" />
      </div>
    )
  if (state === 'new')
    return (
      <>
        <h1 className="flex items-center gap-3 text-2xl font-semibold">
          Invoices <EnvironmentBadge name="staging" size="staging" />
        </h1>
        <EmptyState title="Nothing runs here yet" action={<Button size="lg">Plan the first release</Button>}>
          You see every change and its price before anything is created.
        </EmptyState>
      </>
    )
  return <Running failing={state === 'failing'} />
}

function Running({ failing }: { failing: boolean }) {
  const row = overview[failing ? 0 : 1]
  const alert = attention[0]
  if (!row || !alert) return null
  const env = failing ? row.environment : production
  const waiting = groupChanges(plan.plan_summary?.resources ?? [], plan.access)
  const services = plan.services.filter((service) => service.name === 'web').concat({ name: 'mailer', image_uri: null, path: null, command: 'node mailer.js', release_command: null, cpu: 256, memory: 512, min_tasks: 1, max_tasks: 1 })

  return (
    <>
      <ProductionBand />
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 space-y-1">
          <h1 className="flex flex-wrap items-center gap-3 text-2xl font-semibold">
            {row.project.name} <EnvironmentBadge name={env.name} size={env.size} />
          </h1>
          <p className="flex items-center gap-1 text-sm">
            <a href={env.url ?? '#'} target="_blank" rel="noreferrer" dir="ltr" className="inline-flex min-h-6 items-center gap-1.5 font-mono break-all text-primary underline-offset-4 hover:underline">
              {env.url} <ExternalLink className="size-3.5 shrink-0" aria-hidden />
            </a>
            <CopyButton text={env.url ?? ''} what="the address" />
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline">Roll back…</Button>
          <Button>New release</Button>
        </div>
      </header>

      <Tabs defaultValue="Overview">
        <TabsList aria-label="Parts of this environment">
          {TABS.map((tab) => (
            <TabsTrigger key={tab} value={tab}>
              {tab}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="Overview" className="space-y-8">
          <Cells label="State of this environment">
            <Cell label="Health" data-needs-api detail={failing ? <>since <Time at={row.health.since} /></> : <>answers in {row.health.latency_ms} ms, checked <Time at={row.health.checked_at} /></>}>
              <HealthBadge health={row.health} />
            </Cell>
            <Cell label="Release" data-needs-api detail={<>live since <Time at={row.release?.at ?? null} /></>}>
              <code dir="ltr" className="font-mono">{shortSha(row.release?.commit_sha ?? '')}</code>
            </Cell>
            <Cell label="Released by" data-needs-api>
              <Person actor={row.release?.by ?? null} />
            </Cell>
            <Cell label="Price a month" detail={<>budget <Money usd={env.settings.monthly_budget_usd} /></>}>
              <Money usd={row.monthly_usd} />
            </Cell>
            <Cell label="Waits for approval" detail={failing ? undefined : <Time at={plan.created_at} />}>
              {failing ? 'Nothing' : '1 plan'}
            </Cell>
            <Cell label="Open alerts" data-needs-api>
              {row.open_alerts || 'None'}
            </Cell>
          </Cells>

          {failing ? (
            <Banner tone="bad" title={alert.title} action={<Button variant="outline">See the logs since then</Button>}>
              {alert.text} The last release was <Time at={row.release?.at ?? null} />.
            </Banner>
          ) : (
            <Banner
              tone="warn"
              title={`Release ${shortSha(plan.commit_sha)} waits for a decision`}
              action={
                <Button asChild>
                  <Link href="/design/plan">Read the plan</Link>
                </Button>
              }
            >
              {planSentence(waiting)} Asked for by {facts.requested_by.name}.
            </Banner>
          )}

          <Section id="traffic" title="Visitors" aside="Last 6 hours">
            <Charts />
          </Section>

          <div className="grid gap-x-10 gap-y-8 xl:grid-cols-2">
            <Section id="services" title="What runs">
              <DataTable
                caption="Services of this environment"
                rows={services}
                rowKey={(service) => service.name}
                empty={null}
                columns={[
                  { id: 'name', header: 'Service', lead: true, cell: (s) => <span className="font-medium">{s.name}</span> },
                  { id: 'reach', header: 'Reached by', cell: (s) => (s.path ? <>visitors, at <code dir="ltr" className="font-mono text-[0.8125rem]">{s.path}</code></> : 'nobody, works in the background') },
                  { id: 'copies', header: 'Copies', cell: (s) => <span className="tabular-nums">{s.min_tasks === s.max_tasks ? s.min_tasks : `${s.min_tasks} to ${s.max_tasks}`}</span> },
                  { id: 'size', header: 'Each', cell: (s) => <span className="whitespace-nowrap tabular-nums">{s.cpu / 1024} vCPU, {formatMemory(s.memory)}</span> }
                ]}
              />
              <p className="text-sm text-muted-foreground">
                PostgreSQL 17 on {env.settings.database.instance_class} with a standby, and a cache on {env.settings.cache.node_type}.
              </p>
            </Section>
            <Section id="trouble" title="Latest errors in the logs" aside={`${logs.filter((l) => looksLikeTrouble(l.text)).length} in 5 minutes`}>
              <LogView title="Errors" tools={false} lines={logs.filter((l) => looksLikeTrouble(l.text))} />
            </Section>
          </div>

          <Section id="history" title="Releases">
            <DataTable
              caption="Releases of this environment"
              rows={history}
              rowKey={(d) => d.id}
              empty={null}
              columns={[
                { id: 'what', header: 'Release', lead: true, cell: (d) => <span className="font-medium">{KIND[d.kind]} <code dir="ltr" className="font-mono text-[0.8125rem] font-normal">{shortSha(d.commit_sha)}</code></span> },
                { id: 'state', header: 'State', cell: (d) => <DeploymentBadge status={d.status} /> },
                { id: 'who', header: 'Who', cell: (d) => <span data-needs-api><Person actor={d.by} /></span> },
                { id: 'when', header: 'When', by: (d) => d.created_at, cell: (d) => <Time at={d.created_at} show="both" /> }
              ]}
              sort={{ id: 'when', down: true }}
            />
          </Section>
        </TabsContent>
        <TabsContent value="Logs">
          <LogView title="Log lines of all services" lines={logs} />
        </TabsContent>
        {TABS.slice(2).map((tab) => (
          <TabsContent key={tab} value={tab}>
            <EmptyState title={`“${tab}” is not part of the prototype`}>It keeps what it does today and takes the new components.</EmptyState>
          </TabsContent>
        ))}
      </Tabs>
    </>
  )
}
