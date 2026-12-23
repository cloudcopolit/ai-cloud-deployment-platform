import type { Prices, PublicPlan } from '@/lib/api/schemas'

/** "$29.00", "EGP 900.00": the same way the invoices write it. */
export function formatMoney(amount: number, currency = 'USD'): string {
  const number = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Math.abs(amount))
  const sign = amount < 0 ? '−' : ''
  return currency === 'USD' ? `${sign}$${number}` : `${sign}${currency} ${number}`
}

/** A price in a sentence: no cents where there are none. */
export function shortMoney(amount: number, currency = 'USD'): string {
  return formatMoney(amount, currency).replace(/\.00$/, '')
}

/** "10% of the first $1,000, 7% up to $10,000, 5% above" */
export function shareInWords(steps: Prices['aws_share']): string {
  return steps
    .map((step, at) => {
      const percent = `${step.percent}%`
      if (step.up_to_usd === null) return at ? `${percent} above` : percent
      return at ? `${percent} up to ${shortMoney(step.up_to_usd)}` : `${percent} of the first ${shortMoney(step.up_to_usd)}`
    })
    .join(', ')
}

const count = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`

export function isFree({ prices }: Pick<PublicPlan, 'prices'>): boolean {
  return !(prices.project || prices.environment || prices.server || prices.aws_share.length)
}

/** What a plan costs and holds, part by part, for the comparison of the plans. */
export function planParts({
  prices,
  limits,
  currency
}: Pick<PublicPlan, 'prices' | 'limits' | 'currency'>): { name: string; text: string }[] {
  const price = (amount: number) => shortMoney(amount, currency)
  const free = !(prices.project || prices.environment || prices.server || prices.aws_share.length)
  const more = limits.max_environments ? '' : `, each one more ${price(prices.environment)}`
  return [
    {
      name: 'Projects',
      text: free
        ? count(limits.max_projects ?? 0, 'project')
        : `${price(prices.project)} for each that runs${prices.projects_at_least ? `, at least ${prices.projects_at_least}` : ''}`
    },
    {
      name: 'Environments',
      text: limits.max_environments
        ? `${count(limits.max_environments, 'environment')}${limits.production ? '' : ', no production'}`
        : `Production and ${prices.environments_included - 1} more in each project${more}`
    },
    {
      name: 'AWS',
      text: prices.aws_share.length
        ? `${shareInWords(prices.aws_share)} of what your applications cost there${
            prices.aws_share_limit ? `, never more than ${price(prices.aws_share_limit)} for one environment` : ''
          }`
        : 'No share'
    },
    { name: 'Your own servers', text: prices.server ? `${price(prices.server)} for each` : 'Included' },
    {
      name: 'Analyses with AI',
      text: free ? `${prices.ai_runs_included} a month` : `${prices.ai_runs_included} a month for each project`
    }
  ]
}

export function monthName(day: string): string {
  return new Intl.DateTimeFormat('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(
    new Date(`${day}T00:00:00Z`)
  )
}

export function dayName(iso: string): string {
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).format(
    new Date(iso)
  )
}
