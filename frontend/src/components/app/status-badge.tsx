import { Ban, CheckCircle2, CircleDashed, CircleDot, Clock, Loader2, OctagonX, PauseCircle, SkipForward, Timer, TriangleAlert } from 'lucide-react'

import type { Tone } from '@/lib/deployments/status'
import { cn } from '@/lib/utils'

const TONE: Record<Tone, { className: string; Icon: typeof Clock }> = {
  info: { className: 'border-info/50 text-info', Icon: CircleDot },
  ok: { className: 'border-success/50 text-success', Icon: CheckCircle2 },
  warn: { className: 'border-warning/60 text-warning', Icon: TriangleAlert },
  bad: { className: 'border-destructive/50 text-destructive', Icon: OctagonX },
  muted: { className: 'border-border-strong text-muted-foreground', Icon: CircleDashed }
}

/** The only badge for a state. Words say it, the shape repeats it, the color comes third (WCAG 1.4.1). */
export function StatusBadge({
  label,
  tone,
  Icon = TONE[tone].Icon,
  moving = false,
  className
}: {
  label: string
  tone: Tone
  Icon?: typeof Clock
  /** work goes on */
  moving?: boolean
  className?: string
}) {
  const Mark = moving ? Loader2 : Icon
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap',
        TONE[tone].className,
        className
      )}
    >
      <Mark className={cn('size-3.5 shrink-0', moving && 'animate-spin')} aria-hidden />
      {label}
    </span>
  )
}

const JOB: Record<string, { label: string; tone: Tone; Icon?: typeof Clock }> = {
  QUEUED: { label: 'Queued', tone: 'muted', Icon: Clock },
  RUNNING: { label: 'Running', tone: 'info' },
  SUCCESS: { label: 'Succeeded', tone: 'ok' },
  BLOCKED: { label: 'Blocked — needs input', tone: 'warn', Icon: PauseCircle },
  FAILED: { label: 'Failed', tone: 'bad' },
  TIMED_OUT: { label: 'Timed out', tone: 'bad', Icon: Timer },
  CANCELLED: { label: 'Cancelled', tone: 'muted', Icon: Ban },
  SKIPPED: { label: 'Skipped', tone: 'muted', Icon: SkipForward }
}

/** The state of an analysis or one of its steps. */
export function JobBadge({ status, compact = false }: { status: string; compact?: boolean }) {
  const job = JOB[status] ?? { label: status, tone: 'muted' as const }
  return <StatusBadge label={compact && status === 'BLOCKED' ? 'Blocked' : job.label} tone={job.tone} Icon={job.Icon} moving={status === 'RUNNING'} />
}
