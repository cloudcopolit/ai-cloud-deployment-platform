import type { PublicPlan } from '@/lib/api/schemas'
import { planParts } from '@/lib/billing'
import { cn } from '@/lib/utils'
import { useText } from '#text'

/** What a plan costs and holds. The same parts in the same order for each plan. */
export function PlanParts({ plan, className }: { plan: Pick<PublicPlan, 'prices' | 'limits' | 'currency'>; className?: string }) {
  const t = useText()
  return (
    <dl className={cn('space-y-2.5 text-sm', className)}>
      {planParts(plan, t).map((part) => (
        <div key={part.name}>
          <dt className="text-xs text-muted-foreground">{t(part.name)}</dt>
          <dd>{part.text}</dd>
        </div>
      ))}
    </dl>
  )
}
