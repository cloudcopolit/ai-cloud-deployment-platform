'use client'

import { useState } from 'react'
import { Check, ChevronRight, Loader2, Minus, X } from 'lucide-react'

import { SpriteIcon } from '@/components/brand/icons'
import type { DeployStep } from '@/lib/api/schemas'
import { STEP_COPY, visibleSteps } from '@/lib/deployments/status'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'

const MARK: Record<string, { className: string; Icon?: typeof Check; spin?: boolean }> = {
  RUNNING: { className: 'border-primary/60 text-primary', Icon: Loader2, spin: true },
  SUCCESS: { className: 'border-success/50 bg-success/10 text-success', Icon: Check },
  FAILED: { className: 'border-destructive/60 bg-destructive/10 text-destructive', Icon: X },
  SKIPPED: { className: 'text-muted-foreground', Icon: Minus }
}

function Mark({ status }: { status: string }) {
  const { className, Icon, spin } = MARK[status] ?? { className: 'border-dashed border-border-strong' }
  return (
    <span className={cn('grid size-6 place-items-center rounded-full border bg-background', className)}>
      {Icon ? <Icon className={cn('size-3.5', spin && 'animate-spin')} aria-hidden /> : null}
    </span>
  )
}

/** One short line about what a step produced, next to its title. */
function summary(step: DeployStep): string | null {
  const out = step.output_data ?? {}
  if (step.step_type === 'BUILD') {
    if (out.reused === true) return 'this version was built before'
    if (step.status === 'RUNNING' && typeof out.phase === 'string') return out.phase.toLowerCase().replaceAll('_', ' ')
  }
  if (step.step_type === 'SOURCE' && typeof out.files === 'number') return `${out.files} files`
  if (step.step_type === 'PLAN' && typeof out.add === 'number')
    return `${out.add} new, ${String(out.change)} changed, ${String(out.destroy)} removed`
  if (step.step_type === 'RELEASE' && typeof out.command === 'string') return out.command
  if (step.step_type === 'ROLLOUT' && typeof out.running === 'number') return `${out.running} running`
  return step.status === 'SKIPPED' ? 'not needed' : null
}

function Step({ step, now, last }: { step: DeployStep; now: number; last: boolean }) {
  const running = step.status === 'RUNNING'
  // an open log follows a running or failed step until the person decides otherwise
  const [choice, setChoice] = useState<boolean | null>(null)
  const log = Array.isArray(step.output_data?.log_tail) ? (step.output_data.log_tail as string[]) : []
  const expandable = log.length > 0
  const open = expandable && (choice ?? (step.status === 'FAILED' || (running && step.step_type === 'BUILD')))
  const copy = STEP_COPY[step.step_type] ?? { title: step.step_type, icon: 'ui-workflow' as const }
  const started = step.started_at ? Date.parse(step.started_at) : null
  const ended = step.completed_at ? Date.parse(step.completed_at) : running ? now : null
  const line = summary(step)

  return (
    <li className="relative pl-9">
      {!last ? <span aria-hidden className="absolute top-7 bottom-[-0.75rem] left-3 w-px bg-border" /> : null}
      <span className="absolute top-0.5 left-0">
        <Mark status={step.status} />
      </span>
      <button
        type="button"
        disabled={!expandable}
        aria-expanded={expandable ? open : undefined}
        onClick={() => setChoice(!open)}
        className="-mx-2 flex w-[calc(100%+1rem)] items-center gap-2 rounded-md px-2 py-1 text-left enabled:hover:bg-muted/60"
      >
        <SpriteIcon name={copy.icon} className="size-4 text-muted-foreground" />
        <span className="min-w-0">
          <span
            className={cn(
              'block truncate text-sm',
              running && 'shimmer-text font-medium',
              step.status === 'FAILED' && 'font-medium text-destructive',
              (step.status === 'QUEUED' || step.status === 'SKIPPED') && 'text-muted-foreground'
            )}
          >
            {copy.title}
            <span className="sr-only"> ({step.status.toLowerCase()})</span>
          </span>
          {line ? <span className="block truncate text-xs text-muted-foreground">{line}</span> : null}
        </span>
        <span className="ml-auto shrink-0 font-mono text-xs text-muted-foreground tabular-nums">
          {started && ended && step.status !== 'SKIPPED' ? formatDuration(ended - started) : ''}
        </span>
        {expandable ? (
          <ChevronRight
            className={cn('size-4 shrink-0 text-muted-foreground transition-transform', open && 'rotate-90')}
            aria-hidden
          />
        ) : (
          <span className="size-4 shrink-0" />
        )}
      </button>
      {step.error_message ? <p className="mt-1 text-sm text-destructive">{step.error_message}</p> : null}
      {open ? (
        <pre
          tabIndex={0}
          aria-label={`Log: ${copy.title}`}
          className="mt-2 max-h-96 overflow-auto rounded-lg bg-black p-3 font-mono text-xs leading-relaxed text-zinc-200 ring-1 ring-white/10"
        >
          {log.join('\n')}
        </pre>
      ) : null}
    </li>
  )
}

export function DeploymentSteps({ steps, now }: { steps: DeployStep[]; now: number }) {
  const shown = visibleSteps(steps)
  return (
    <ol aria-label="Deployment steps" className="space-y-3">
      {shown.map((step, i) => (
        <Step key={step.id} step={step} now={now} last={i === shown.length - 1} />
      ))}
    </ol>
  )
}
