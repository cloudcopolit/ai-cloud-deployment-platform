import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { PrintButton } from '@/components/app/print-button'
import { ErrorState, Notice } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { InvoiceSchema, type Invoice } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { dayName, formatMoney, monthName } from '@/lib/billing'
import { InvoiceStatus } from '../../_components/invoice-status'
import { InvoiceLines } from './_components/invoice-lines'
import { PayInvoice } from './_components/pay-invoice'

export const metadata = { title: 'Invoice' }

type Params = Promise<{ teamId: string; invoiceId: string }>

export default function InvoicePage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full rounded-xl" />}>
      <InvoiceContent params={params} />
    </Suspense>
  )
}

function Party({ label, lines }: { label: string; lines: (string | null | undefined)[] }) {
  return (
    <div>
      <h2 className="text-xs text-muted-foreground">{label}</h2>
      <p className="mt-1 text-sm whitespace-pre-line">{lines.filter(Boolean).join('\n') || '—'}</p>
    </div>
  )
}

function Totals({ invoice: i }: { invoice: Invoice }) {
  const rows: [string, number][] = [
    ['Sum', i.subtotal],
    ['Credit', -i.credit],
    [`Taxes, ${i.tax_percent}%`, i.tax]
  ]
  return (
    <dl className="ms-auto grid w-full max-w-xs grid-cols-[1fr_auto] gap-x-6 gap-y-1.5 text-sm">
      {rows
        .filter(([, amount], at) => at === 0 || amount)
        .map(([name, amount]) => (
          <div key={name} className="contents">
            <dt className="text-muted-foreground">{name}</dt>
            <dd className="text-end tabular-nums">{formatMoney(amount, i.currency)}</dd>
          </div>
        ))}
      <dt className="border-t pt-1.5 font-semibold">To pay</dt>
      <dd className="border-t pt-1.5 text-end font-semibold tabular-nums">{formatMoney(i.total, i.currency)}</dd>
    </dl>
  )
}

const WAY: Record<string, string> = { bank: 'By bank transfer', paymob: 'On the payment page' }

async function InvoiceContent({ params }: { params: Params }) {
  const { invoiceId } = await params
  const answer = await apiGet(`/invoices/${invoiceId}`, InvoiceSchema)
  if (!answer.ok) return <ErrorState failure={answer} />
  const i = answer.data
  return (
    <>
      <PageHeader
        title={
          <>
            Invoice {i.name} <InvoiceStatus invoice={i} />
          </>
        }
        description={`${i.plan_name}, ${monthName(i.period_start)}: ${dayName(i.period_start)} to ${dayName(i.period_end)}`}
        actions={<PrintButton />}
      />
      {i.status === 'VOID' ? (
        <Notice title="This invoice was taken back">
          {i.void_reason} You do not pay it. If the month costs something, it gets another invoice.
        </Notice>
      ) : null}
      {i.status === 'OPEN' ? <PayInvoice invoice={i} /> : null}
      <article
        aria-label={`Invoice ${i.name}`}
        className="space-y-6 rounded-xl border bg-card p-5 sm:p-6 print:border-0 print:p-0"
      >
        <div className="grid gap-6 sm:grid-cols-3">
          <Party label="From" lines={[i.seller]} />
          <Party label="For" lines={[i.buyer.name, i.buyer.address, i.buyer.tax_id ? `Tax number ${i.buyer.tax_id}` : null]} />
          <Party
            label="Dates"
            lines={[
              `Written on ${dayName(i.issued_at)}`,
              i.status === 'OPEN' ? `To be paid until ${dayName(i.due_at)}` : null,
              i.paid_at ? `Paid on ${dayName(i.paid_at)}` : null
            ]}
          />
        </div>
        <InvoiceLines invoice={i} />
        <Totals invoice={i} />
      </article>
      {i.payments.length ? <Payments invoice={i} /> : null}
    </>
  )
}

function Payments({ invoice: i }: { invoice: Invoice }) {
  return (
    <section aria-labelledby="payments" className="space-y-3 print:hidden">
      <h2 id="payments" className="text-lg font-semibold">
        Payments
      </h2>
      <ul className="divide-y rounded-xl border text-sm">
        {i.payments.map((payment) => (
          <li key={payment.created_at} className="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <span>
              {WAY[payment.provider] ?? payment.provider}, {dayName(payment.settled_at ?? payment.created_at)}
            </span>
            <span className="tabular-nums">
              {payment.status === 'FAILED' ? 'It did not work' : formatMoney(payment.amount, i.currency)}
              {payment.refunded ? `, ${formatMoney(payment.refunded, i.currency)} sent back` : ''}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}
