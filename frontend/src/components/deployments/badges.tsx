import { ShieldAlert } from 'lucide-react'

import { StatusBadge } from '@/components/app/status-badge'
import type { EnvironmentSize, Health } from '@/lib/api/schemas'
import { deploymentStatus, type Tone } from '@/lib/deployments/status'
import type { Plain } from '@/lib/text/say'
import { cn } from '@/lib/utils'
import { useText } from '#text'

/* Production is filled, everything else is an outline: it stands out in both themes and without
   color, and leaves amber to what is wrong. */
const SIZE: Record<EnvironmentSize, string> = {
  development: 'border-dashed border-border-strong text-muted-foreground',
  staging: 'border-border-strong text-foreground',
  production: 'border-foreground bg-foreground text-background'
}

export function DeploymentBadge({ status, moving = false }: { status: string; moving?: boolean }) {
  const t = useText()
  const { label, tone } = deploymentStatus(status)
  return <StatusBadge label={t(label)} tone={tone} moving={moving} />
}

/** The name people gave it, and "production" in words when the name does not say so. */
export function EnvironmentBadge({ name, size }: { name: string; size: EnvironmentSize }) {
  const t = useText()
  return (
    <span
      title={t('{name}: {size} size', { name, size: t(size) })}
      className={cn(
        'inline-flex items-center gap-1 rounded-sm border px-1.5 py-0.5 text-xs font-semibold whitespace-nowrap',
        SIZE[size]
      )}
    >
      {size === 'production' ? <ShieldAlert className="size-3.5" aria-hidden /> : null}
      <bdi>{name}</bdi>
      {size === 'production' && !/prod/i.test(name) ? <span className="font-normal">{t('production')}</span> : null}
    </span>
  )
}

const HEALTH: Record<Health['state'], { label: Plain; tone: Tone }> = {
  healthy: { label: 'Healthy', tone: 'ok' },
  failing: { label: 'Does not answer', tone: 'bad' },
  // never green when nobody looks
  unwatched: { label: 'Not watched', tone: 'muted' },
  nothing_runs: { label: 'Nothing runs', tone: 'muted' },
  // outside of the hours somebody chose
  asleep: { label: 'Sleeps', tone: 'muted' }
}

export function HealthBadge({ health }: { health: Health }) {
  const t = useText()
  const { label, tone } = HEALTH[health.state]
  return <StatusBadge label={t(label)} tone={tone} />
}

/** On top of every page that changes production. */
export function ProductionBand() {
  const t = useText()
  return (
    <p className="flex items-center gap-2 rounded-lg bg-foreground px-3.5 py-2 text-sm font-semibold text-background">
      <ShieldAlert className="size-4 shrink-0" aria-hidden />
      <span>
        {t('Production.')} <span className="font-normal">{t('What you change here, your customers see.')}</span>
      </span>
    </p>
  )
}
