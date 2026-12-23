'use client'

import { useCallback, useEffect, useState } from 'react'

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
import { Field } from './fields'

const SPANS = [
  { hours: 1, label: 'Last hour' },
  { hours: 6, label: 'Last 6 hours' },
  { hours: 24, label: 'Last day' },
  { hours: 72, label: 'Last 3 days' },
  { hours: 168, label: 'Last 7 days' }
]

type Shown = { metrics: Metrics; from: number; to: number }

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
        if (result.ok && result.data.metrics) setShown({ metrics: result.data.metrics, from: to - hours * 3_600_000, to })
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
          {(id) => (
            <Select
              id={id}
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
      {!shown && !failure ? <Skeleton className="h-80 w-full rounded-2xl" /> : null}
      {shown && !found.length ? <EmptyState title="Nothing here is measured">A site made of files uses no processor and no memory.</EmptyState> : null}
      {shown && found.length ? (
        <div aria-busy={busy} className={cn('space-y-5 transition-opacity', busy && 'opacity-60')}>
          {found.map((group) => (
            <Panel key={group.of} title={group.title}>
              <div className="grid gap-x-8 gap-y-6 md:grid-cols-2 xl:grid-cols-3">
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
  return (
    <details className="rounded-2xl border bg-card p-4 sm:p-5">
      <summary className="cursor-pointer font-semibold">These numbers as a table</summary>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left text-muted-foreground">
              {['What', 'Measure'].map((name) => (
                <th key={name} className="py-2 pr-4 font-medium">
                  {name}
                </th>
              ))}
              {['Lowest', 'Average', 'Highest', 'Latest'].map((name) => (
                <th key={name} className="py-2 pr-4 text-right font-medium">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {found.flatMap((group) =>
              group.series.map((series) => {
                const numbers = summary(series)
                return (
                  <tr key={`${group.of}/${series.name}`} className="border-b last:border-0">
                    <td className="py-2 pr-4">{group.title}</td>
                    <td className="py-2 pr-4 whitespace-nowrap">{TITLES[series.name]}</td>
                    {(['lowest', 'average', 'highest', 'latest'] as const).map((key) => (
                      <td key={key} className="py-2 pr-4 text-right whitespace-nowrap tabular-nums">
                        {numbers ? formatValue(numbers[key], series.unit) : '—'}
                      </td>
                    ))}
                  </tr>
                )
              })
            )}
          </tbody>
        </table>
      </div>
    </details>
  )
}
