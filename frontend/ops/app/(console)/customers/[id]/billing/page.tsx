import { PageHeader } from '@/components/app/page-header'
import { ErrorState, Notice } from '@/components/app/states'
import { formatMoney } from '@/lib/billing'
import { Action } from '~/components/action'
import { Back } from '~/components/back'
import { AmountField, Invoices } from '~/components/billing'
import { Cell, Figure, Figures, Section, Table } from '~/components/table'
import { Time } from '~/components/time'
import { get, type Schemas } from '~/lib/api'
import { words } from '~/lib/text'

export const metadata = { title: 'Billing of a customer' }

export default async function CustomerBillingPage({ params }: { params: Promise<{ id: string }> }) {
  const id = encodeURIComponent((await params).id)
  const found = await get<Schemas['CustomerBilling']>(`/customers/${id}/billing`)
  if (!found.ok) return <ErrorState failure={found} />
  const b = found.data
  return (
    <>
      <Back href={`/customers/${id}`}>The customer</Back>
      <PageHeader
        title={b.details.name ?? 'No billing details yet'}
        description={
          <span className="whitespace-pre-line">
            {[b.details.address, b.details.tax_id ? `Tax number ${b.details.tax_id}` : null].filter(Boolean).join('\n')}
          </span>
        }
        actions={
          <Action
            label="Give credit"
            title="Give this team a credit"
            explain="The next invoices use it up before anything is to pay. What was given in 30 days counts together."
            path={`/customers/${id}/credit`}
            seenBy="customer"
            fields={<AmountField label={`How much, in ${b.currency}`} />}
          />
        }
      />
      {b.unpaid_since ? (
        <Notice tone="warning" title="New work of this team waits">
          An invoice is late, since <Time at={b.unpaid_since} />. What runs keeps running.
        </Notice>
      ) : null}
      <Figures label="Numbers">
        <Figure name="Plan" value={b.plan ?? 'None'} note={b.price_version ? `prices ${b.price_version}` : undefined} />
        <Figure name="This month until now" value={formatMoney(b.this_month, b.currency)} />
        <Figure
          name="AWS this month"
          value={formatMoney(b.aws_so_far_usd)}
          note={`about ${formatMoney(b.aws_expected_usd)} at its end`}
        />
        <Figure name="Credit" value={formatMoney(b.credit, b.currency)} />
      </Figures>
      <Section title="Invoices">
        <Invoices rows={b.invoices} team={false} empty="No invoice yet." />
      </Section>
      <Section title="Payments">
        <Table
          label="Payments"
          head={['When', 'Way', 'Order', 'State', '#Amount', '#Sent back', '']}
          empty="Nothing was paid yet."
        >
          {b.payments.map((payment) => (
            <tr key={payment.id}>
              <Cell>
                <Time at={payment.settled_at ?? payment.created_at} />
              </Cell>
              <Cell>{payment.provider === 'bank' ? 'Bank transfer' : words(payment.provider)}</Cell>
              <Cell className="font-mono text-xs">{payment.provider_order}</Cell>
              <Cell>{words(payment.status)}</Cell>
              <Cell number>{formatMoney(payment.amount, payment.currency)}</Cell>
              <Cell number>{payment.refunded ? formatMoney(payment.refunded, payment.currency) : '—'}</Cell>
              <Cell>
                {payment.status === 'PAID' && payment.provider !== 'bank' && payment.refunded < payment.amount ? (
                  <Action
                    label="Send back"
                    title="Send money back"
                    explain="It goes back the way it came, within a minute. This cannot be undone."
                    path={`/payments/${payment.id}/refund`}
                    seenBy="customer"
                    tone="destructive"
                    done="It is on its way."
                    fields={<AmountField label={`How much, in ${payment.currency}`} most={payment.amount - payment.refunded} />}
                  />
                ) : null}
              </Cell>
            </tr>
          ))}
        </Table>
      </Section>
      <Section title="Credit">
        <Table label="Credit" head={['When', 'Why', '#Amount']} empty="This team never had a credit.">
          {b.credits.map((credit) => (
            <tr key={`${credit.created_at}-${credit.reason}`}>
              <Cell>
                <Time at={credit.created_at} />
              </Cell>
              <Cell>{credit.reason}</Cell>
              <Cell number>{formatMoney(credit.amount, credit.currency)}</Cell>
            </tr>
          ))}
        </Table>
      </Section>
    </>
  )
}
