import { Loader2 } from 'lucide-react'

import type { EnvironmentSize } from '@/lib/api/schemas'
import { deploymentStatus, type Tone } from '@/lib/deployments/status'
import { cn } from '@/lib/utils'

const TONE: Record<Tone, string> = {
  info: 'border-info/50 text-info',
  ok: 'border-success/50 text-success',
  warn: 'border-warning/60 text-warning',
  bad: 'border-destructive/50 text-destructive',
  muted: 'border-border-strong text-muted-foreground'
}

const SIZE: Record<EnvironmentSize, string> = {
  development: 'border-border-strong bg-muted text-muted-foreground',
  staging: 'border-info/50 bg-info/10 text-info',
  production: 'border-warning/60 bg-warning/10 text-warning'
}

/** The words carry the status; the color only repeats it (WCAG 1.4.1). */
export function StatusBadge({ label, tone, moving = false }: { label: string; tone: Tone; moving?: boolean }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap',
        TONE[tone]
      )}
    >
      {moving ? <Loader2 className="size-3 animate-spin" aria-hidden /> : null}
      {label}
    </span>
  )
}

export function DeploymentBadge({ status, moving = false }: { status: string; moving?: boolean }) {
  const { label, tone } = deploymentStatus(status)
  return <StatusBadge label={label} tone={tone} moving={moving} />
}

export function EnvironmentBadge({ name, size }: { name: string; size: EnvironmentSize }) {
  return (
    <span
      title={`${name}: ${size} size`}
      className={cn(
        'inline-flex items-center rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-semibold',
        SIZE[size]
      )}
    >
      {name}
    </span>
  )
}
