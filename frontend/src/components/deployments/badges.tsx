import { ShieldAlert } from 'lucide-react'

import { StatusBadge } from '@/components/app/status-badge'
import type { EnvironmentSize } from '@/lib/api/schemas'
import { deploymentStatus } from '@/lib/deployments/status'
import { cn } from '@/lib/utils'

/* Production is filled, everything else is an outline: it stands out in both themes and without
   color, and leaves amber to what is wrong. */
const SIZE: Record<EnvironmentSize, string> = {
  development: 'border-dashed border-border-strong text-muted-foreground',
  staging: 'border-border-strong text-foreground',
  production: 'border-foreground bg-foreground text-background'
}

export function DeploymentBadge({ status, moving = false }: { status: string; moving?: boolean }) {
  const { label, tone } = deploymentStatus(status)
  return <StatusBadge label={label} tone={tone} moving={moving} />
}

/** The name people gave it, and "production" in words when the name does not say so. */
export function EnvironmentBadge({ name, size }: { name: string; size: EnvironmentSize }) {
  return (
    <span
      title={`${name}: ${size} size`}
      className={cn(
        'inline-flex items-center gap-1 rounded-sm border px-1.5 py-0.5 text-xs font-semibold whitespace-nowrap',
        SIZE[size]
      )}
    >
      {size === 'production' ? <ShieldAlert className="size-3.5" aria-hidden /> : null}
      {name}
      {size === 'production' && !/prod/i.test(name) ? <span className="font-normal">production</span> : null}
    </span>
  )
}
