import type { Prices, PublicPlan } from '@/lib/api/schemas'
import type { Language } from '@/lib/text/language'
import { ENGLISH, type Plain, type Say } from '@/lib/text/say'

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
export function shareInWords(steps: Prices['aws_share'], t: Say = ENGLISH): string {
  return t.list(
    steps.map((step, at) => {
      const percent = `${step.percent}%`
      if (step.up_to_usd === null) return at ? t('{percent} above', { percent }) : percent
      const limit = shortMoney(step.up_to_usd)
      return at ? t('{percent} up to {limit}', { percent, limit }) : t('{percent} of the first {limit}', { percent, limit })
    })
  )
}

export function isFree({ prices }: Pick<PublicPlan, 'prices'>): boolean {
  return !(prices.project || prices.environment || prices.server || prices.aws_share.length)
}

/** What a plan costs and holds, part by part, for the comparison of the plans. */
export function planParts(
  { prices, limits, currency }: Pick<PublicPlan, 'prices' | 'limits' | 'currency'>,
  t: Say = ENGLISH
): { name: Plain; text: string }[] {
  const price = (amount: number) => shortMoney(amount, currency)
  const free = isFree({ prices })
  const count = prices.ai_runs_included
  const environments =
    limits.max_environments === 1 ? t('1 environment') : t('{count} environments', { count: limits.max_environments ?? 0 })
  const share = shareInWords(prices.aws_share, t)
  return [
    {
      name: 'Projects',
      text: free
        ? limits.max_projects === 1
          ? t('1 project')
          : t('{count} projects', { count: limits.max_projects ?? 0 })
        : prices.projects_at_least
          ? t('{price} for each that runs, at least {count}', { price: price(prices.project), count: prices.projects_at_least })
          : t('{price} for each that runs', { price: price(prices.project) })
    },
    {
      name: 'Environments',
      text: limits.max_environments
        ? limits.production
          ? environments
          : t('{environments}, no production', { environments })
        : t('Production and {count} more in each project, each one more {price}', {
            count: prices.environments_included - 1,
            price: price(prices.environment)
          })
    },
    {
      name: 'AWS',
      text: prices.aws_share.length
        ? prices.aws_share_limit
          ? t('{share} of what your applications cost there, never more than {limit} for one environment', {
              share,
              limit: price(prices.aws_share_limit)
            })
          : t('{share} of what your applications cost there', { share })
        : t('No share')
    },
    { name: 'Your own servers', text: prices.server ? t('{price} for each', { price: price(prices.server) }) : t('Included') },
    {
      name: 'Analyses with AI',
      text: free ? t('{count} a month', { count }) : t('{count} a month for each project', { count })
    }
  ]
}

export function monthName(day: string, language: Language = 'en'): string {
  return new Intl.DateTimeFormat(language === 'ar' ? 'ar-EG-u-nu-latn' : 'en-US', {
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC'
  }).format(new Date(`${day}T00:00:00Z`))
}

export function dayName(iso: string): string {
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).format(
    new Date(iso)
  )
}
