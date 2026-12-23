'use client'

import { DataTable } from '@/components/app/data-table'
import { EmptyState } from '@/components/app/states'
import type { Invoice } from '@/lib/api/schemas'
import { formatMoney } from '@/lib/billing'

/** Every line says how it was counted, so that somebody can count it again. */
export function InvoiceLines({ invoice: i }: { invoice: Invoice }) {
  return (
    <DataTable
      caption={`Lines of invoice ${i.name}`}
      rows={i.lines.map((line, at) => ({ ...line, id: `${at}` }))}
      rowKey={(line) => line.id}
      empty={<EmptyState title="Nothing on this invoice" />}
      columns={[
        { id: 'text', header: 'What', lead: true, cell: (line) => <span className="font-medium">{line.text}</span> },
        { id: 'how', header: 'How it was counted', cell: (line) => <span className="text-muted-foreground">{line.how}</span> },
        {
          id: 'amount',
          header: 'Amount',
          align: 'end',
          cell: (line) => <span className="tabular-nums">{formatMoney(line.amount, i.currency)}</span>
        }
      ]}
    />
  )
}
