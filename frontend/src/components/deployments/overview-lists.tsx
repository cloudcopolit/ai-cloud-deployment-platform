import Link from '@/components/app/link'
import { OctagonX, TriangleAlert } from 'lucide-react'

import { MoneyChange } from '@/components/app/money'
import { Person } from '@/components/app/person'
import { Section } from '@/components/app/section'
import { Time } from '@/components/app/time'
import { Written } from '@/components/app/written'
import { DeploymentBadge, EnvironmentBadge } from '@/components/deployments/badges'
import { ChangeCounts } from '@/components/deployments/plan-changes'
import { useMovedRows } from '@/components/motion/use-moved-rows'
import { Button } from '@/components/ui/button'
import type { Attention, RecentDeployment, WaitingPlan } from '@/lib/api/schemas'
import { countChanges, groupChanges, planSentence } from '@/lib/deployments/changes'
import { shortSha } from '@/lib/format'
import type { Plain, Text } from '@/lib/text/say'
import { useText } from '#text'

function Release({ sha }: { sha: string }) {
  return (
    <code dir="ltr" className="font-mono text-[0.8125rem]">
      {shortSha(sha)}
    </code>
  )
}

export function WaitingPlans({ plans }: { plans: WaitingPlan[] }) {
  const t = useText()
  if (!plans.length) return null
  const mine = plans.some((plan) => plan.your_decision === 'allowed')
  return (
    <Section id="waiting" title={mine ? t('Waits for your decision') : t('Waits for a decision')}>
      <ul className="space-y-3">
        {plans.map((plan) => {
          const changes = groupChanges(plan.plan_summary?.resources ?? [], plan.access)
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

const TITLE: Record<Attention['kind'], Plain> = {
  alert: 'Alert',
  failed: 'The last deployment did not work',
  silent: 'The server is silent'
}

export function AttentionList({ items }: { items: Attention[] }) {
  const t = useText()
  if (!items.length) return null
  return (
    <Section id="attention" title={t('Needs a look')}>
      <ul className="divide-y rounded-xl border">
        {items.map((item) => {
          const bad = item.kind !== 'silent'
          const Icon = bad ? OctagonX : TriangleAlert
          const place = `/projects/${item.project_id}/environments/${item.environment.id}`
          const href =
            item.kind === 'failed'
              ? `/projects/${item.project_id}/deployments/${item.deployment_id}`
              : `${place}${item.kind === 'alert' ? '?tab=alerts' : ''}`
          return (
            <li
              key={`${item.environment.id}${item.kind}${item.since}${item.text}`}
              className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-3 gap-y-2 p-4 sm:grid-cols-[1.25rem_minmax(0,1fr)_auto]"
            >
              <Icon className={bad ? 'mt-0.5 size-5 text-destructive' : 'mt-0.5 size-5 text-warning'} aria-hidden />
              <div className="min-w-0 space-y-1">
                <h3 className="flex flex-wrap items-center gap-x-2 gap-y-1 font-medium">
                  {t(TITLE[item.kind])}
                  <bdi className="font-normal text-muted-foreground">{item.project_name}</bdi>
                  <EnvironmentBadge {...item.environment} />
                </h3>
                <Written as="p" text={t.known(item.text)} className="max-w-prose text-sm break-words" />
                <p className="text-xs text-muted-foreground">{t.rich('Since {time}', { time: <Time at={item.since} /> })}</p>
              </div>
              <Button asChild variant="outline" className="max-sm:col-start-2 max-sm:w-fit">
                <Link href={href}>
                  {t('Look at it')}
                  <span className="sr-only">: {t.list([t(TITLE[item.kind]), item.project_name, item.environment.name])}</span>
                </Link>
              </Button>
            </li>
          )
        })}
      </ul>
    </Section>
  )
}

const KIND = {
  release: '{place}: release {commit}',
  promotion: '{place}: promotion of {commit}',
  rollback: '{place}: way back to {commit}'
} as const satisfies Record<RecentDeployment['kind'], Text>

export function RecentChanges({ deployments }: { deployments: RecentDeployment[] }) {
  const t = useText()
  const rows = useMovedRows<HTMLOListElement>(deployments.map(({ id }) => id).join())
  if (!deployments.length) return null
  return (
    <Section id="recent" title={t('Recent changes')}>
      <ol ref={rows} className="divide-y rounded-xl border">
        {deployments.map((d) => (
          <li
            key={d.id}
            data-row={d.id}
            className="grid items-center gap-x-4 gap-y-1 px-4 py-2.5 text-sm max-lg:grid-cols-[minmax(0,1fr)_auto] lg:grid-cols-[8rem_minmax(0,1fr)_14rem_11rem]"
          >
            <span className="text-muted-foreground max-lg:order-3">
              <Time at={d.created_at} />
            </span>
            <Link href={`/projects/${d.project_id}/deployments/${d.id}`} className="min-w-0 py-0.5 break-words hover:underline">
              {t.rich(KIND[d.kind], {
                place: <bdi>{t.list([d.project_name, d.environment.name])}</bdi>,
                commit: <Release sha={d.commit_sha} />
              })}
            </Link>
            <span className="min-w-0 max-lg:order-4 max-lg:justify-self-end">
              <Person actor={d.requested_by} className="text-muted-foreground" />
            </span>
            <span className="max-lg:justify-self-end">
              <DeploymentBadge status={d.status} moving={!d.terminal} />
            </span>
          </li>
        ))}
      </ol>
    </Section>
  )
}
