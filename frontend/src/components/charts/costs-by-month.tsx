'use client'

import { useMemo, useState } from 'react'

import { Section } from '@/components/app/section'
import { EmptyState, ErrorState } from '@/components/app/states'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { CostMonthSchema, type CostMonth } from '@/lib/api/schemas'
import { formatMoney } from '@/lib/billing'
import { monthsAsBars, stackOf } from '@/lib/charts/stack'
import { useLive } from '@/lib/query/use-live'
import { StackedBars } from './stacked-bars'

type By = 'project' | 'client'

function stackBy(months: CostMonth[], by: By) {
  return stackOf(
    monthsAsBars(months),
    months.flatMap(({ first, projects }) =>
      projects.map((one) => ({
        bar: first,
        id: by === 'project' ? one.project_id : (one.client_id ?? 'nobody'),
        name: by === 'project' ? one.project : (one.client ?? 'No client'),
        value: one.usd
      }))
    ),
    by === 'project' ? 'Other projects' : 'Other clients'
  )
}

/** What AWS cost in the last months, and for what. Read when somebody opens the page that has it. */
export function CostsByMonth({ path, by: first = 'project' }: { path: string; by?: By }) {
  // a client's own page has one client, so there is nothing to choose
  const team = path.startsWith('/teams/')
  const { data: months, failure } = useLive({ path: `${path}/costs?months=6`, schema: CostMonthSchema.array() })
  const [by, setBy] = useState<By>(first)
  const stack = useMemo(() => (months ? stackBy(months, by) : null), [months, by])
  const several = team && (months?.some(({ projects }) => projects.some((one) => one.client_id)) ?? false)
  return (
    <Section
      id="costs"
      title="AWS, month by month"
      aside={
        several ? (
          <label className="flex items-center gap-2">
            By
            <Select value={by} onChange={(event) => setBy(event.target.value as By)} className="w-auto">
              <option value="project">project</option>
              <option value="client">client</option>
            </Select>
          </label>
        ) : (
          'You pay AWS yourself'
        )
      }
    >
      {failure ? (
        <ErrorState failure={failure} />
      ) : !stack ? (
        <Skeleton className="h-72 rounded-xl" />
      ) : stack.groups.length ? (
        <StackedBars stack={stack} label="What AWS cost month by month" of="Month" format={(usd) => formatMoney(usd)} />
      ) : (
        <EmptyState title="No costs at AWS yet">They are counted from the first day on which something runs there.</EmptyState>
      )}
    </Section>
  )
}
