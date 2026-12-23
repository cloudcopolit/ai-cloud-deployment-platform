import { Check } from 'lucide-react'

import { Cell, Cells } from '@/components/app/cells'
import { EnvironmentBadge } from '@/components/deployments/badges'
import { ChangeCounts, DangerousChanges } from '@/components/deployments/plan-changes'
import { useText } from '#text'
import { countChanges, groupChanges, planSentence } from '@/lib/deployments/changes'

const change = (address: string, type: string, action: string) => ({
  address,
  type,
  action
})

/* An invented plan, drawn with the components of the real page. */
const CHANGES = groupChanges(
  [
    change('module.cache[0].aws_elasticache_replication_group.this', 'aws_elasticache_replication_group', 'replace'),
    change('module.services[0].aws_ecs_service.this["mailer"]', 'aws_ecs_service', 'delete'),
    change('module.services[0].aws_ecs_service.this["web"]', 'aws_ecs_service', 'update'),
    change('module.services[0].aws_ecs_service.this["search"]', 'aws_ecs_service', 'create'),
    change('module.services[0].aws_ecs_task_definition.this["search"]', 'aws_ecs_task_definition', 'create')
  ],
  'private'
)

/** What somebody approves, as it looks in the product. */
export function PlanSheet() {
  const t = useText()
  return (
    <figure>
      <div className="relative">
        <div aria-hidden className="absolute inset-0 translate-x-2 translate-y-2 rtl:-translate-x-2 rounded-xl border bg-muted" />
        <div className="relative space-y-4 rounded-xl border border-border-strong bg-card p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-semibold">
              {t.rich('Bookshop, release {commit}', {
                commit: <bdi className="font-mono text-[0.9375rem] font-medium">8c21f4e</bdi>
              })}
            </p>
            <EnvironmentBadge name="production" size="production" />
          </div>
          <p>{planSentence(CHANGES, t)}</p>
          <DangerousChanges changes={CHANGES.dangerous} />
          <ChangeCounts counts={countChanges(CHANGES)} />
          <Cells label={t('About this plan')} className="grid-cols-2! md:grid-cols-3!">
            <Cell label={t('Price a month')} detail={t.rich('{amount} with this plan', { amount: <bdi dir="ltr">+$23.36</bdi> })}>
              $148.60
            </Cell>
            <Cell label={t('Rules')} detail={t('budget {amount}', { amount: '$200.00' })}>
              {t('{kept} of {all} kept', { kept: 7, all: 7 })}
            </Cell>
            <Cell label={t('Approved by')} detail={t('23 Dec 2026, 09:14 UTC')} className="max-md:col-span-2">
              <span className="flex items-center gap-1.5">
                <Check className="size-4 text-success" aria-hidden /> Mariam Adel
              </span>
            </Cell>
          </Cells>
        </div>
      </div>
      <figcaption className="mt-6 text-sm text-muted-foreground">
        {t('An example of a plan. Nothing in it runs before somebody approves exactly this version.')}
      </figcaption>
    </figure>
  )
}
