import { Check } from 'lucide-react'

import { Cell, Cells } from '@/components/app/cells'
import { EnvironmentBadge } from '@/components/deployments/badges'
import { ChangeCounts, DangerousChanges } from '@/components/deployments/plan-changes'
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
  return (
    <figure>
      <div className="relative">
        <div aria-hidden className="absolute inset-0 translate-x-2 translate-y-2 rounded-xl border bg-muted" />
        <div className="relative space-y-4 rounded-xl border border-border-strong bg-card p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-semibold">
              Bookshop, release <span className="font-mono text-[0.9375rem] font-medium">8c21f4e</span>
            </p>
            <EnvironmentBadge name="production" size="production" />
          </div>
          <p>{planSentence(CHANGES)}</p>
          <DangerousChanges changes={CHANGES.dangerous} />
          <ChangeCounts counts={countChanges(CHANGES)} />
          <Cells label="About this plan" className="grid-cols-2! md:grid-cols-3! xl:grid-cols-3!">
            <Cell label="Price a month" detail="+$23.36 with this plan">
              $148.60
            </Cell>
            <Cell label="Rules" detail="budget $200.00">
              7 of 7 kept
            </Cell>
            <Cell label="Approved by" detail="23 Dec 2026, 09:14 UTC" className="max-md:col-span-2">
              <span className="flex items-center gap-1.5">
                <Check className="size-4 text-success" aria-hidden /> Mariam Adel
              </span>
            </Cell>
          </Cells>
        </div>
      </div>
      <figcaption className="mt-6 text-sm text-muted-foreground">
        An example of a plan. Nothing in it runs before somebody approves exactly this version.
      </figcaption>
    </figure>
  )
}
