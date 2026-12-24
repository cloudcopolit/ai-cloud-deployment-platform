'use client'

import { DataTable } from '@/components/app/data-table'
import { Money } from '@/components/app/money'
import type { ArchitecturePlan, PlanComponent } from '@/lib/api/schemas'
import { describe } from './catalog'

/** The same as the drawing, for people who do not see it: every part, its service and its reason. */
export function PartsTable({ parts }: { parts: PlanComponent[] }) {
  return (
    <DataTable
      caption="Parts of this design"
      rows={parts}
      rowKey={(part) => part.id}
      empty={null}
      columns={[
        {
          id: 'part',
          header: 'Part',
          lead: true,
          cell: (part) => (
            <>
              <span className="block font-medium">{describe(part).service}</span>
              <code className="font-mono text-xs break-all text-muted-foreground">{part.id}</code>
            </>
          )
        },
        { id: 'why', header: 'Why', cell: (part) => <span className="block max-w-prose">{part.rationale}</span> },
        {
          id: 'needs',
          header: 'Needs',
          cell: (part) => (
            <span className="block font-mono text-xs break-words text-muted-foreground lg:max-w-72">
              {part.depends_on.join(', ') || '—'}
            </span>
          )
        }
      ]}
    />
  )
}

export function PriceTable({ cost }: { cost: ArchitecturePlan['cost'] }) {
  return (
    <div className="space-y-2">
      <DataTable
        caption="Price of each part"
        rows={cost.lines}
        rowKey={(line) => line.component_id}
        empty={null}
        sort={{ id: 'usd', down: true }}
        columns={[
          {
            id: 'part',
            header: 'Part',
            lead: true,
            cell: (line) => <code className="font-mono text-[0.8125rem]">{line.component_id}</code>
          },
          { id: 'basis', header: 'Calculated from', cell: (line) => <span className="text-muted-foreground">{line.basis}</span> },
          {
            id: 'usd',
            header: 'A month',
            align: 'end',
            by: (line) => line.monthly_usd,
            cell: (line) => <Money usd={line.monthly_usd} />
          }
        ]}
      />
      <p className="text-xs text-muted-foreground">
        AWS price list as of {cost.pricing_as_of}, 730 hours a month. The plan of a deployment calculates it again from what will
        really be made.
      </p>
    </div>
  )
}
