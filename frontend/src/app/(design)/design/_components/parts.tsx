import { ShieldAlert } from 'lucide-react'

import { StatusBadge } from '@/components/app/status-badge'
import type { Tone } from '@/lib/deployments/status'
import type { Health } from '../_data/proposed'

const HEALTH: Record<Health['state'], { label: string; tone: Tone }> = {
  healthy: { label: 'Healthy', tone: 'ok' },
  failing: { label: 'Does not answer', tone: 'bad' },
  // never green when nobody looks
  unwatched: { label: 'Not watched', tone: 'muted' },
  nothing_runs: { label: 'Nothing runs', tone: 'muted' }
}

export function HealthBadge({ health }: { health: Health }) {
  return <StatusBadge {...HEALTH[health.state]} />
}

/** On top of every page that changes production. */
export function ProductionBand() {
  return (
    <p className="flex items-center gap-2 rounded-lg bg-foreground px-3.5 py-2 text-sm font-semibold text-background">
      <ShieldAlert className="size-4 shrink-0" aria-hidden />
      <span>
        Production. <span className="font-normal">What you change here, your customers see.</span>
      </span>
    </p>
  )
}

export function Section({
  title,
  number,
  aside,
  children,
  id
}: {
  title: string
  /** sections of a plan have numbers, so that people can talk about "section 1" */
  number?: number
  aside?: React.ReactNode
  children: React.ReactNode
  id: string
}) {
  return (
    <section aria-labelledby={id} className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 id={id} className="flex gap-2.5 text-lg font-semibold">
          {number ? <span className="text-muted-foreground tabular-nums">{number}</span> : null}
          {title}
        </h2>
        {aside ? <div className="text-sm text-muted-foreground">{aside}</div> : null}
      </div>
      {children}
    </section>
  )
}
