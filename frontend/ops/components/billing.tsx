import Link from 'next/link'

import { Field } from '@/components/app/field'
import { StatusBadge } from '@/components/app/status-badge'
import { Input } from '@/components/ui/input'
import { dayName, formatMoney, monthName } from '@/lib/billing'
import type { Schemas } from '~/lib/api'
import { Action } from './action'
import { Cell, Table } from './table'

type InvoiceRow = Schemas['InvoiceRow']

function State({ invoice }: { invoice: InvoiceRow }) {
  if (invoice.late) return <StatusBadge label="Late" tone="bad" />
  if (invoice.status === 'PAID') return <StatusBadge label="Paid" tone="ok" />
  if (invoice.status === 'VOID') return <StatusBadge label="Taken back" tone="muted" />
  return <StatusBadge label="Open" tone="warn" />
}

export function AmountField({ label, most }: { label: string; most?: number }) {
  return (
    <Field label={label}>
      {(control) => (
        <Input {...control} name="amount" type="number" step="0.01" min="0.01" max={most} required inputMode="decimal" />
      )}
    </Field>
  )
}

/** What can be done with an open invoice. What it says is never changed. */
function InvoiceActions({ invoice }: { invoice: InvoiceRow }) {
  const amount = formatMoney(invoice.total, invoice.currency)
  return (
    <div className="flex justify-end gap-2">
      <Action
        label="It was paid by bank"
        title={`${invoice.name}: ${amount} arrived on our account`}
        explain="Look at the bank account first. The invoice counts as paid, and new work goes on."
        path={`/invoices/${invoice.id}/transfer`}
        seenBy="customer"
        fields={
          <Field label="Reference of the transfer" hint="As the bank shows it. Each one can be noted once.">
            {(control) => <Input {...control} name="reference" required minLength={3} maxLength={64} />}
          </Field>
        }
      />
      <Action
        label="More time"
        title={`${invoice.name}: due later`}
        explain="If new work of the team waits because of this invoice, it goes on at once."
        path={`/invoices/${invoice.id}/more-time`}
        numbers={['days']}
        seenBy="customer"
        fields={
          <Field label="How many days more">
            {(control) => <Input {...control} name="days" type="number" min={1} max={60} defaultValue={7} required />}
          </Field>
        }
      />
      <Action
        label="Take back"
        title={`Take back ${invoice.name}`}
        explain="For an invoice that is wrong. It keeps its number and nobody pays it. Within an hour the month gets a new one."
        path={`/invoices/${invoice.id}/take-back`}
        seenBy="customer"
        tone="destructive"
      />
    </div>
  )
}

export function Invoices({ rows, team = true, empty }: { rows: InvoiceRow[]; team?: boolean; empty: string }) {
  return (
    <Table
      label="Invoices"
      head={['Invoice', ...(team ? ['Team'] : []), 'Month', 'State', 'To be paid until', '#Total', '']}
      empty={empty}
    >
      {rows.map((invoice) => (
        <tr key={invoice.id}>
          <Cell className="font-medium whitespace-nowrap">{invoice.name}</Cell>
          {team ? (
            <Cell>
              <Link href={`/customers/${invoice.team_id}/billing`} className="underline-offset-4 hover:underline">
                {invoice.team_name}
              </Link>
            </Cell>
          ) : null}
          <Cell className="whitespace-nowrap">{monthName(invoice.period_start)}</Cell>
          <Cell>
            <State invoice={invoice} />
          </Cell>
          <Cell className="whitespace-nowrap">{invoice.status === 'OPEN' ? dayName(invoice.due_at) : '—'}</Cell>
          <Cell number>{formatMoney(invoice.total, invoice.currency)}</Cell>
          <Cell>{invoice.status === 'OPEN' ? <InvoiceActions invoice={invoice} /> : null}</Cell>
        </tr>
      ))}
    </Table>
  )
}
