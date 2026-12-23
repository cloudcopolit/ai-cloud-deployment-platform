import type { Metadata } from 'next'
import Link from 'next/link'

import { ErrorState, Notice } from '@/components/app/states'
import { PublicPage } from '@/components/public/frame'
import { PlanParts } from '@/components/public/plan-parts'
import { PlanEstimateSchema, PublicPlansSchema, type PublicPlan } from '@/lib/api/schemas'
import { askApi } from '@/lib/api/server'
import { isFree, shortMoney } from '@/lib/billing'
import { Calculator } from './_components/calculator'
import { queryOf, START } from './_components/usage'

export const metadata: Metadata = {
  title: 'Prices',
  description:
    'You pay AWS yourself, at their prices. CloudPilot counts the projects that run, by the day, and never stops an application because of an invoice.',
  alternates: { canonical: '/prices' }
}
// read with every visit: a new price must not wait for a new release
export const dynamic = 'force-dynamic'

const RULES = [
  {
    title: 'You pay AWS yourself',
    text: 'Everything runs in your own account, at the prices of AWS, with your credits and discounts. We never resell it.'
  },
  {
    title: 'Counted by the day',
    text: 'A project counts from the day something of it runs. Looking at a repository and its design does not begin one.'
  },
  {
    title: 'An invoice stops nothing that runs',
    text: 'You have 14 days to pay. After that new deployments wait, and your applications go on as before.'
  },
  {
    title: 'You can leave with everything',
    text: 'Detach an environment, and it goes on in your account without CloudPilot. We no longer charge for it.'
  }
]

function perProject(plan: PublicPlan): string {
  if (isFree(plan)) return 'for one project'
  return plan.prices.projects_at_least ? `for each project, from ${plan.prices.projects_at_least}` : 'for each project'
}

export default async function PricesPage() {
  const [found, first] = await Promise.all([
    askApi('/plans', PublicPlansSchema),
    askApi(`/plans/estimate?${queryOf(START)}`, PlanEstimateSchema.array())
  ])
  return (
    <PublicPage here="/prices">
      <header className="max-w-3xl space-y-3 pt-4 pb-10">
        <h1 className="font-brand text-5xl leading-none font-semibold text-balance sm:text-6xl">You pay for what runs</h1>
        <p className="text-lg text-muted-foreground">
          What your applications cost goes from you to AWS, directly. CloudPilot charges for looking after them.
        </p>
      </header>
      {found.ok ? (
        <div className="space-y-14">
          {found.data.enabled ? null : (
            <Notice title="Nothing is charged yet">
              CloudPilot does not take money at the moment. These are the prices we plan. Nobody pays them without choosing a plan
              first.
            </Notice>
          )}
          <section aria-labelledby="plans" className="space-y-4">
            <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
              <h2 id="plans" className="text-2xl font-semibold">
                Plans
              </h2>
              <p className="text-sm text-muted-foreground">For a month, without taxes</p>
            </div>
            <ul className="grid gap-4 lg:grid-cols-3">
              {found.data.plans.map((plan) => (
                <li key={plan.code} className="flex flex-col gap-4 rounded-xl border bg-card p-5">
                  <div>
                    <h3 className="font-semibold">{plan.name}</h3>
                    <p className="mt-1 font-brand text-4xl leading-none font-semibold tabular-nums">
                      {shortMoney(plan.prices.project, plan.currency)}
                      <span className="font-sans text-sm font-normal text-muted-foreground"> {perProject(plan)}</span>
                    </p>
                  </div>
                  <PlanParts plan={plan} className="flex-1 border-t pt-4" />
                </li>
              ))}
            </ul>
          </section>
          <section aria-labelledby="yours" className="space-y-4">
            <div className="max-w-2xl space-y-1">
              <h2 id="yours" className="text-2xl font-semibold">
                What would it be for you?
              </h2>
              <p className="text-muted-foreground">Counted the same way as an invoice, for a month of 30 days.</p>
            </div>
            <Calculator first={first.ok ? first.data : null} />
          </section>
          <section aria-labelledby="rules" className="space-y-5">
            <h2 id="rules" className="text-2xl font-semibold">
              What does not change
            </h2>
            <dl className="grid gap-x-10 gap-y-6 sm:grid-cols-2">
              {RULES.map((rule) => (
                <div key={rule.title} className="border-t-2 border-foreground pt-3">
                  <dt className="font-semibold">{rule.title}</dt>
                  <dd className="mt-1 text-muted-foreground">{rule.text}</dd>
                </div>
              ))}
            </dl>
            <p>
              <Link href="/guide/billing" className="underline underline-offset-4">
                How each line of an invoice is counted
              </Link>
            </p>
          </section>
        </div>
      ) : (
        <ErrorState failure={found} />
      )}
    </PublicPage>
  )
}
