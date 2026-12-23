import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { StatusBadge } from '@/components/app/status-badge'
import { shareInWords, shortMoney } from '@/lib/billing'
import { ProposePrices } from '~/components/propose-prices'
import { Cell, Section, Table } from '~/components/table'
import { Time } from '~/components/time'
import { get, type Schemas } from '~/lib/api'

export const metadata = { title: 'Prices' }

type Version = Schemas['PriceVersionRead']
const STATE = {
  LIVE: { label: 'Sold now', tone: 'ok' },
  PROPOSED: { label: 'Waits for a second person', tone: 'warn' },
  RETIRED: { label: 'No longer sold', tone: 'muted' },
  REFUSED: { label: 'Refused', tone: 'muted' }
} as const

function said({ prices: p, currency, usd_rate }: Version): string {
  const price = (amount: number) => shortMoney(amount, currency)
  return [
    `${price(p.project)} a project${p.projects_at_least ? `, at least ${p.projects_at_least}` : ''}`,
    `${price(p.environment)} an environment beyond ${p.environments_included}`,
    `${price(p.server)} a server`,
    p.aws_share.length ? `${shareInWords(p.aws_share)} of AWS` : 'no share of AWS',
    p.aws_share_limit ? `at most ${price(p.aws_share_limit)} an environment` : null,
    `${p.ai_runs_included} analyses with AI, ${price(p.ai_run)} each beyond`,
    usd_rate === 1 ? null : `a dollar is ${price(usd_rate)}`
  ]
    .filter(Boolean)
    .join(' · ')
}

export default async function PricesPage() {
  const found = await get<Version[]>('/prices')
  if (!found.ok) return <ErrorState failure={found} />
  const live = found.data.filter((version) => version.status === 'LIVE' && version.plan !== 'FREE')
  return (
    <>
      <PageHeader
        title="Prices"
        description="A team keeps the prices it chose. New ones count for whoever chooses the plan after that, and always take two people."
        actions={<ProposePrices live={live} />}
      />
      <Section title="All versions">
        <Table label="Versions of prices" head={['Plan', 'Prices', 'State', '#Teams', 'Why']} empty="There are no prices yet.">
          {found.data.map((version) => (
            <tr key={version.id}>
              <Cell className="whitespace-nowrap">
                <span className="font-medium">{version.plan_name}</span>{' '}
                <span className="text-muted-foreground">
                  {version.number}, {version.currency}
                </span>
              </Cell>
              <Cell className="max-w-xl">{said(version)}</Cell>
              <Cell>
                <StatusBadge {...STATE[version.status as keyof typeof STATE]} />
              </Cell>
              <Cell number>{version.teams}</Cell>
              <Cell className="max-w-xs">
                {version.note}
                <div className="text-xs text-muted-foreground">
                  {version.made_by ?? 'CloudPilot'}, <Time at={version.published_at ?? version.created_at} />
                </div>
              </Cell>
            </tr>
          ))}
        </Table>
      </Section>
    </>
  )
}
