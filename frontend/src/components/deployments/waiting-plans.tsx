'use client'

import Link from '@/components/app/link'
import { MoneyChange } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { Section } from '@/components/app/section'
import { Time } from '@/components/app/time'
import { EnvironmentBadge } from '@/components/deployments/badges'
import { ChangeCounts } from '@/components/deployments/plan-changes'
import { Button } from '@/components/ui/button'
import type { WaitingPlan } from '@/lib/api/schemas'
import { countChanges, groupChanges, planSentence } from '@/lib/deployments/changes'
import { shortSha } from '@/lib/format'
import { useText } from '#text'

/* What a plan does, in words, needs a description of every kind of resource. Pages fetch this file
   only when a plan waits (lazy-plans.ts). */

const changesOf = (plan: Pick<WaitingPlan, 'plan_summary' | 'access'>) =>
  groupChanges(plan.plan_summary?.resources ?? [], plan.access)

export function PlanInWords({ plan }: { plan: Pick<WaitingPlan, 'plan_summary' | 'access'> }) {
  return planSentence(changesOf(plan), useText())
}

function Release({ sha }: { sha: string }) {
  return (
    <code dir="ltr" className="font-mono text-[0.8125rem]">
      {shortSha(sha)}
    </code>
  )
}

export function WaitingPlans({ plans }: { plans: WaitingPlan[] }) {
  const t = useText()
  const mine = plans.some((plan) => plan.your_decision === 'allowed')
  return (
    <Section id="waiting" title={mine ? t('Waits for your decision') : t('Waits for a decision')}>
      <ul className="space-y-3">
        {plans.map((plan) => {
          const changes = changesOf(plan)
          return (
            <li
              key={plan.id}
              className="grid gap-4 rounded-xl border border-border-strong p-4 lg:grid-cols-[minmax(0,1fr)_17rem_auto] lg:items-center"
            >
              <div className="min-w-0 space-y-1.5">
                <h3 className="flex flex-wrap items-center gap-2 font-medium">
                  <bdi>{plan.project_name}</bdi> <EnvironmentBadge {...plan.environment} />
                  <span className="font-normal text-muted-foreground">
                    {t.rich('release {commit}', { commit: <Release sha={plan.commit_sha} /> })}
                  </span>
                </h3>
                <p>{planSentence(changes, t)}</p>
                <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
                  <Person actor={plan.requested_by} />
                  <Time at={plan.created_at} />
                  {plan.monthly_change === null ? null : (
                    <span>{t.rich('{change} a month', { change: <MoneyChange usd={plan.monthly_change} /> })}</span>
                  )}
                </p>
              </div>
              <ChangeCounts counts={countChanges(changes)} />
              <div className="space-y-1.5">
                <Button asChild variant={plan.your_decision === 'allowed' ? 'default' : 'outline'} className="w-full lg:w-auto">
                  <Link href={`/projects/${plan.project_id}/deployments/${plan.id}`}>
                    {plan.your_decision === 'allowed' ? t('Review the plan') : t('Look at the plan')}
                    <span className="sr-only">
                      : {plan.project_name}, {plan.environment.name}
                    </span>
                  </Link>
                </Button>
                {plan.your_decision === 'second_person' ? (
                  <p className="text-xs text-muted-foreground">{t('Somebody else decides')}</p>
                ) : plan.your_decision === 'second_factor' ? (
                  <p className="text-xs text-muted-foreground">{t('Needs a second factor')}</p>
                ) : null}
              </div>
            </li>
          )
        })}
      </ul>
    </Section>
  )
}
