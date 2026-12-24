import Link from '@/components/app/link'

import { Cell, Cells } from '@/components/app/cells'
import { DataTable } from '@/components/app/data-table'
import { Section } from '@/components/app/section'
import { EmptyState, Notice } from '@/components/app/states'
import { CostsByMonth } from '@/components/charts/costs-by-month'
import { StackedBars } from '@/components/charts/stacked-bars'
import { Button } from '@/components/ui/button'
import type { Billing, Team } from '@/lib/api/schemas'
import { dayName, formatMoney, monthName } from '@/lib/billing'
import { stackOf } from '@/lib/charts/stack'
import { may } from '@/lib/permissions'
import { BillingDetailsForm, RealCosts, SpendingLimitsForm } from './billing-forms'
import { BillingPlans } from './billing-plans'
import { InvoiceStatus } from './invoice-status'

/** What the team uses, what that costs, and everything it can decide about it. */
export function BillingPanel({ team, billing }: { team: Team; billing: Billing }) {
  const open = billing.invoices.filter((invoice) => invoice.status === 'OPEN')
  const { month, runs, spend } = billing
  // oldest first, in one currency, and without those that were taken back
  const invoiced = billing.invoices
    .filter((one) => one.status !== 'VOID' && one.currency === billing.invoices[0].currency)
    .slice(0, 12)
    .reverse()
  const plan = billing.plans.find((offer) => offer.current)
  return (
    <div className="space-y-8">
      {billing.enabled ? null : (
        <Notice title="CloudPilot costs nothing yet">
          There are no invoices, and no limits of a plan. Your applications run in your own account, and you pay for them there.
        </Notice>
      )}
      <Cells label="This month">
        {billing.enabled ? <Cell label="Plan">{billing.plan_name ?? '—'}</Cell> : null}
        {month ? (
          <Cell label="CloudPilot until now" detail="without taxes">
            {formatMoney(month.total, month.currency)}
          </Cell>
        ) : null}
        <Cell label="AWS until now" detail="you pay AWS yourself">
          {formatMoney(spend.so_far)}
        </Cell>
        <Cell label="AWS at the end of the month" detail="if nothing changes">
          {formatMoney(spend.expected)}
        </Cell>
        <Cell label="Analyses with AI" detail={runs.included === null ? 'this month' : `of ${runs.included} in the plan`}>
          {runs.made}
        </Cell>
        {billing.enabled ? (
          <Cell label="Credit" detail="used for the next invoice">
            {formatMoney(billing.credit, plan?.currency)}
          </Cell>
        ) : null}
      </Cells>

      <CostsByMonth path={`/teams/${team.id}`} />

      {month ? (
        <Section
          id="lines"
          title={`${monthName(month.first)} until now`}
          aside="By the day, in UTC. The invoice is made of the same lines."
        >
          <DataTable
            caption="What this month comes to until now"
            rows={month.lines.map((line, at) => ({ ...line, id: `${at}` }))}
            rowKey={(line) => line.id}
            empty={
              <EmptyState title="Nothing to pay this month">
                A project costs something from the day on which one of its environments runs.
              </EmptyState>
            }
            columns={[
              { id: 'text', header: 'What', lead: true, cell: (line) => <span className="font-medium">{line.text}</span> },
              {
                id: 'how',
                header: 'How it is counted',
                cell: (line) => <span className="text-muted-foreground">{line.how}</span>
              },
              {
                id: 'amount',
                header: 'Amount',
                align: 'end',
                cell: (line) => <span className="tabular-nums">{formatMoney(line.amount, month.currency)}</span>
              }
            ]}
          />
        </Section>
      ) : null}

      {billing.enabled ? <BillingPlans teamId={team.id} billing={billing} /> : null}

      {billing.enabled && (billing.invoices.length || billing.plan !== 'FREE') ? (
        <Section
          id="invoices"
          title="Invoices"
          aside={open.length ? `${open.length} to pay` : 'Written on the third day of the next month'}
        >
          {invoiced.length > 2 ? (
            <StackedBars
              label="Invoices month by month"
              of="Month"
              className="h-40"
              format={(amount) => formatMoney(amount, invoiced[0].currency)}
              stack={stackOf(
                invoiced.map((one) => ({
                  id: one.id,
                  label: monthName(one.period_start).slice(0, 3),
                  full: monthName(one.period_start)
                })),
                invoiced.map((one) => ({ bar: one.id, id: 'total', name: 'Total', value: one.total })),
                'Others'
              )}
            />
          ) : null}
          <DataTable
            caption="Invoices of this team"
            rows={billing.invoices}
            rowKey={(invoice) => invoice.id}
            empty={
              <EmptyState title="No invoice yet">
                The first one comes after the first month with a plan that costs something.
              </EmptyState>
            }
            columns={[
              {
                id: 'name',
                header: 'Invoice',
                lead: true,
                cell: (invoice) => (
                  <Link
                    href={`/team/${team.id}/invoices/${invoice.id}`}
                    className="font-medium underline-offset-4 hover:underline"
                  >
                    {invoice.name}
                  </Link>
                )
              },
              {
                id: 'month',
                header: 'For',
                cell: (invoice) => monthName(invoice.period_start),
                by: (invoice) => invoice.period_start
              },
              { id: 'status', header: 'State', cell: (invoice) => <InvoiceStatus invoice={invoice} /> },
              {
                id: 'due',
                header: 'To be paid until',
                cell: (invoice) => (invoice.status === 'OPEN' ? dayName(invoice.due_at) : '—')
              },
              {
                id: 'total',
                header: 'Total',
                align: 'end',
                cell: (invoice) => <span className="tabular-nums">{formatMoney(invoice.total, invoice.currency)}</span>
              }
            ]}
          />
          {open.length ? (
            <Button asChild>
              <Link href={`/team/${team.id}/invoices/${open[open.length - 1].id}`}>
                Look at {open[open.length - 1].name} and pay it
              </Link>
            </Button>
          ) : null}
        </Section>
      ) : null}

      <SpendingLimitsForm teamId={team.id} billing={billing} />
      <RealCosts billing={billing} mayConnect={may(team, 'connections')} />
      {billing.enabled ? <BillingDetailsForm teamId={team.id} billing={billing} /> : null}
    </div>
  )
}
