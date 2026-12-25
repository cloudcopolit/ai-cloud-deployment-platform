import Link from 'next/link'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState, Notice } from '@/components/app/states'
import { formatMoney } from '@/lib/billing'
import { Invoices } from '~/components/billing'
import { MoneyByMonth } from '~/components/charts'
import { Cell, Figure, Figures, Section, Table } from '~/components/table'
import { Time } from '~/components/time'
import { get, type Schemas } from '~/lib/api'
import { count, words } from '~/lib/text'

export const metadata = { title: 'Billing' }

const WRONG: Record<string, string> = {
  unknown: 'No payment of ours has this order',
  mismatch: 'Another amount than the invoice'
}

export default async function BillingPage() {
  const found = await get<Schemas['BillingOverview']>('/billing')
  if (!found.ok) return <ErrorState failure={found} />
  const b = found.data
  return (
    <>
      <PageHeader
        title="Billing"
        description={`Refunds, credit and transfers above ${formatMoney(b.alone_up_to_usd)} need a second person.`}
      />
      {b.enabled ? null : (
        <Notice title="Billing is off">
          Nobody can choose a plan and no invoice is written. What teams use is noted all the same. BILLING_ENABLED turns it on.
        </Notice>
      )}
      <Figures label="Numbers">
        <Figure name="Teams that pay" value={count.format(b.paying_teams)} />
        <Figure
          name="Paid"
          value={
            b.paid_30_days.length ? b.paid_30_days.map((m) => formatMoney(m.amount, m.currency)).join(' + ') : formatMoney(0)
          }
          note="in 30 days"
        />
        <Figure name="AWS we look after" value={formatMoney(b.aws_30_days_usd)} note="in 30 days, paid by customers to AWS" />
        <Figure
          name="Late invoices"
          value={b.open.filter((invoice) => invoice.late).length}
          note={`of ${b.open.length} open ones`}
        />
      </Figures>
      <Section title="Month by month">
        <MoneyByMonth months={b.months} />
      </Section>
      <Section title="Open invoices">
        <Invoices rows={b.open} empty="Every invoice is paid." />
      </Section>
      <Section title="Money that fits nothing">
        <Table
          label="Messages of the payment provider"
          head={['When', 'What is wrong', 'Transaction', 'Order', '#Amount']}
          empty="Every message of the payment provider fits a payment."
        >
          {b.unmatched.map((event) => (
            <tr key={`${event.facts.id}-${event.received_at}`}>
              <Cell>
                <Time at={event.received_at} />
              </Cell>
              <Cell className="font-medium">{WRONG[event.outcome] ?? words(event.outcome)}</Cell>
              <Cell className="font-mono text-xs">{String(event.facts.id ?? '—')}</Cell>
              <Cell className="font-mono text-xs">{String(event.facts['order.id'] ?? '—')}</Cell>
              <Cell number>
                {formatMoney(Number(event.facts.amount_cents ?? 0) / 100, String(event.facts.currency ?? 'USD'))}
              </Cell>
            </tr>
          ))}
        </Table>
      </Section>
      <Section title="Money sent back">
        <Table label="Refunds" head={['When', 'Team', 'Why', 'State', '#Amount']} empty="Nothing was sent back.">
          {b.refunds.map((refund) => (
            <tr key={refund.id}>
              <Cell>
                <Time at={refund.created_at} />
              </Cell>
              <Cell>
                <Link href={`/customers/${refund.team_id}/billing`} className="underline-offset-4 hover:underline">
                  {refund.team_name}
                </Link>
              </Cell>
              <Cell className="max-w-sm">{refund.reason}</Cell>
              <Cell>
                {words(refund.status)}
                {refund.error ? <div className="text-xs text-destructive">{refund.error} Look at the provider first.</div> : null}
                {refund.status === 'SENDING' ? (
                  <div className="text-xs text-muted-foreground">
                    If it stays here, only the provider’s page knows whether it went.
                  </div>
                ) : null}
              </Cell>
              <Cell number>{formatMoney(refund.amount, refund.currency)}</Cell>
            </tr>
          ))}
        </Table>
      </Section>
    </>
  )
}
