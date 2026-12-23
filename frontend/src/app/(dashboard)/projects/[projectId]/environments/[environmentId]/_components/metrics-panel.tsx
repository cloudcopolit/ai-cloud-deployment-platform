'use client'

import { useCallback, useEffect, useState } from 'react'

import { DataTable } from '@/components/app/data-table'
import { Disclosure } from '@/components/app/disclosure'
import { Field } from '@/components/app/field'
import { EmptyState, ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { LineChart } from '@/components/observe/line-chart'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { inBackground } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import type { Environment, Metrics } from '@/lib/api/schemas'
import { TITLES, formatValue, groups, summary, type Group } from '@/lib/observe/chart'
import { look } from '@/lib/observe/read'
import { cn } from '@/lib/utils'

const SPANS = [
  { hours: 1, label: 'Last hour' },
  { hours: 6, label: 'Last 6 hours' },
  { hours: 24, label: 'Last day' },
  { hours: 72, label: 'Last 3 days' },
  { hours: 168, label: 'Last 7 days' }
]

type Shown = { metrics: Metrics; from: number; to: number; missing: string | null }

export function MetricsPanel({ environment }: { environment: Environment }) {
  const [hours, setHours] = useState(6)
  const [shown, setShown] = useState<Shown | null>(null)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [busy, setBusy] = useState(true)
  const [moment, setMoment] = useState<number | null>(null)

  const load = useCallback(
    async (signal: AbortSignal) => {
      try {
        const result = await look(environment.id, 'metrics', { hours }, signal)
        setFailure(result.ok ? null : result)
        const to = Date.now()
        if (result.ok && result.data.metrics) {
          setShown({ metrics: result.data.metrics, from: to - hours * 3_600_000, to, missing: result.data.message })
        }
        setBusy(false)
      } catch {
        // somebody chose another time before the answer came
      }
    },
    [environment.id, hours]
  )
  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | undefined
    const run = async () => {
      if (!document.hidden) await load(controller.signal)
      inBackground(controller.signal) // from now on the page asks by itself
      if (!controller.signal.aborted) timer = setTimeout(() => void run(), 60_000)
    }
    void run()
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [load])

  const found = shown ? groups(shown.metrics.series) : []
  return (
    <div className="space-y-5">
      <div className="max-w-56">
        <Field label="Time">
          {(control) => (
            <Select
              {...control}
              value={hours}
              onChange={(event) => {
                setBusy(true)
                setHours(Number(event.target.value))
              }}
            >
              {SPANS.map((span) => (
                <option key={span.hours} value={span.hours}>
                  {span.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      {failure ? <ErrorState failure={failure} /> : null}
      {!shown && !failure ? <Skeleton className="h-80 w-full rounded-xl" /> : null}
      {shown?.missing ? <p className="text-sm text-muted-foreground">{shown.missing}</p> : null}
      {shown && !found.length ? (
        <EmptyState title="Nothing here is measured">A site made of files uses no processor and no memory.</EmptyState>
      ) : null}
      {shown && found.length ? (
        <div aria-busy={busy} className={cn('space-y-5 transition-opacity', busy && 'opacity-60')}>
          {found.map((group) => (
            <Panel key={group.of} title={group.title}>
              <div className="grid gap-x-8 gap-y-6 md:grid-cols-2 wide:grid-cols-3">
                {group.series.map((series) => (
                  <LineChart
                    key={series.name}
                    series={series}
                    of={group.title}
                    from={shown.from}
                    to={shown.to}
                    stepS={shown.metrics.step_s}
                    moment={moment}
                    onMoment={setMoment}
                  />
                ))}
              </div>
            </Panel>
          ))}
          <Numbers found={found} />
        </div>
      ) : null}
    </div>
  )
}

/** The same as a table, for people who do not see charts and for copying. */
function Numbers({ found }: { found: Group[] }) {
  const rows = found.flatMap((group) => group.series.map((series) => ({ group: group.title, series, numbers: summary(series) })))
  return (
    <Disclosure title="These numbers as a table">
      <DataTable
        caption="Lowest, average, highest and latest value of each measure"
        rows={rows}
        rowKey={(row) => `${row.group}/${row.series.name}`}
        empty={null}
        wide
        columns={[
          { id: 'of', header: 'What', lead: true, cell: (row) => <span className="font-medium">{row.group}</span> },
          { id: 'name', header: 'Measure', cell: (row) => TITLES[row.series.name] },
          ...(['lowest', 'average', 'highest', 'latest'] as const).map((key) => ({
            id: key,
            header: key.charAt(0).toUpperCase() + key.slice(1),
            align: 'end' as const,
            cell: (row: (typeof rows)[number]) => (
              <span className="whitespace-nowrap tabular-nums">
                {row.numbers ? formatValue(row.numbers[key], row.series.unit) : '—'}
              </span>
            )
          }))
        ]}
      />
    </Disclosure>
  )
}
