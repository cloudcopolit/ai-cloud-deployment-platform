import type { PublicPlan } from '@/lib/api/schemas'
import { planParts } from '@/lib/billing'
import { cn } from '@/lib/utils'

/** What a plan costs and holds. The same parts in the same order for each plan. */
export function PlanParts({ plan, className }: { plan: Pick<PublicPlan, 'prices' | 'limits' | 'currency'>; className?: string }) {
  return (
    <dl className={cn('space-y-2.5 text-sm', className)}>
      {planParts(plan).map((part) => (
        <div key={part.name}>
          <dt className="text-xs text-muted-foreground">{part.name}</dt>
          <dd>{part.text}</dd>
        </div>
      ))}
    </dl>
  )
}
