import type { ArchitecturePlan, PlanComponent } from '@/lib/api/schemas'
import { formatUsd } from '@/lib/format'
import { cn } from '@/lib/utils'
import { describe } from './catalog'

/** Settings that are long lists or texts for machines: what a container is told, how it is built. */
const MACHINE = new Set(['environment', 'arguments', 'entrypoint', 'health_command', 'build_args', 'files', 'accepts'])

function shown(value: unknown): string {
  if (!Array.isArray(value)) return String(value)
  // of a variable the name says enough here; the variables page has the values
  return value.map((item) => String(item).split('=')[0]).join(', ')
}

/** Why a part is there, how it is set, and what it costs. Text of a plan is text, never HTML. */
export function PartDetails({ component, plan }: { component: PlanComponent; plan: ArchitecturePlan }) {
  const cost = plan.cost.lines.find((line) => line.component_id === component.id)
  const config = Object.entries(component.config).filter(([, value]) => value !== null && value !== '')
  return (
    <>
      <p className="font-mono text-xs text-muted-foreground">
        {describe(component).service}
        {component.serves_service ? ` · serves ${component.serves_service}` : ''}
      </p>
      <div>
        <p className="text-xs font-medium text-muted-foreground">Why the Architect chose it</p>
        <p>{component.rationale}</p>
      </div>
      {config.length ? (
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 rounded-lg bg-muted p-2 text-xs">
          {config.map(([name, value]) => (
            <div key={name} className="contents">
              <dt className="text-muted-foreground">{name.replaceAll('_', ' ')}</dt>
              <dd className={cn('font-mono wrap-anywhere', MACHINE.has(name) && 'max-h-24 overflow-y-auto')}>{shown(value)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {component.depends_on.length ? (
        <p className="text-xs text-muted-foreground">Depends on: {component.depends_on.join(', ')}</p>
      ) : null}
      {cost ? (
        <p className="flex justify-between gap-3 border-t pt-2 text-xs">
          <span className="text-muted-foreground">{cost.basis}</span>
          <span className="shrink-0 font-mono">{formatUsd(cost.monthly_usd)}/mo</span>
        </p>
      ) : null}
    </>
  )
}
