'use client'

import { useState } from 'react'
import { Check, ChevronRight, Loader2, Minus, X } from 'lucide-react'

import { Written } from '@/components/app/written'
import { SpriteIcon } from '@/components/brand/icons'
import type { DeployStep } from '@/lib/api/schemas'
import { containersOf, serversOf, STEP_COPY, stepSummary, visibleSteps } from '@/lib/deployments/status'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useText } from '#text'

const MARK: Record<string, { className: string; Icon?: typeof Check; spin?: boolean }> = {
  RUNNING: { className: 'border-info/60 text-info', Icon: Loader2, spin: true },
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

function Step({ step, now, last }: { step: DeployStep; now: number; last: boolean }) {
  const t = useText()
  const running = step.status === 'RUNNING'
  // an open log follows a running or failed step until the person decides otherwise
  const [choice, setChoice] = useState<boolean | null>(null)
  const log = Array.isArray(step.output_data?.log_tail) ? (step.output_data.log_tail as string[]) : []
  const expandable = log.length > 0
  const open = expandable && (choice ?? (step.status === 'FAILED' || (running && step.step_type === 'BUILD')))
  const copy = STEP_COPY[step.step_type]
  const title = t.known(copy?.title ?? step.step_type)
  const started = step.started_at ? Date.parse(step.started_at) : null
  const ended = step.completed_at ? Date.parse(step.completed_at) : running ? now : null
  const line = stepSummary(step, t)
  const parts = [...serversOf(step), ...(running || step.status === 'FAILED' ? containersOf(step, t) : [])]

  return (
    <li className="relative ps-9">
      {!last ? <span aria-hidden className="absolute top-7 bottom-[-0.75rem] start-3 w-px bg-border" /> : null}
      <span className="absolute start-0 top-0.5">
        <Mark status={step.status} />
      </span>
      <button
        type="button"
        disabled={!expandable}
        aria-expanded={expandable ? open : undefined}
        onClick={() => setChoice(!open)}
        className="-mx-2 flex w-[calc(100%+1rem)] items-center gap-2 rounded-md px-2 py-1 text-start enabled:hover:bg-muted"
      >
        <SpriteIcon name={copy?.icon ?? 'ui-workflow'} className="size-4 text-muted-foreground" />
        <span className="min-w-0">
          <span
            className={cn(
              'block truncate text-sm',
              running && 'font-medium',
              step.status === 'FAILED' && 'font-medium text-destructive',
              (step.status === 'QUEUED' || step.status === 'SKIPPED') && 'text-muted-foreground'
            )}
          >
            {title}
            <span className="sr-only"> ({t.known(step.status.toLowerCase())})</span>
          </span>
          {line ? <span className="block truncate text-xs text-muted-foreground">{line}</span> : null}
        </span>
        <span className="ms-auto shrink-0 font-mono text-xs text-muted-foreground tabular-nums">
          {started && ended && step.status !== 'SKIPPED' ? formatDuration(ended - started, t) : ''}
        </span>
        {expandable ? (
          <ChevronRight
            className={cn('size-4 shrink-0 text-muted-foreground transition-transform', open ? 'rotate-90' : 'rtl:rotate-180')}
            aria-hidden
          />
        ) : (
          <span className="size-4 shrink-0" />
        )}
      </button>
      {step.error_message ? <Written as="p" text={step.error_message} className="mt-1 text-sm text-destructive" /> : null}
      {parts.length ? (
        <ul className={cn('mt-1 text-sm', parts.length > 6 ? 'grid gap-x-4 sm:grid-cols-2' : 'space-y-1')}>
          {parts.map((part) => (
            <li key={part.name} className="flex items-start gap-2">
              <span className="scale-75">
                <Mark status={part.status} />
              </span>
              <span className="min-w-0">
                <bdi>{part.name}</bdi>
                {part.note ? <span className="text-muted-foreground">: {part.note}</span> : null}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {open ? (
        <pre
          tabIndex={0}
          aria-label={t('Log: {step}', { step: title })}
          dir="ltr"
          className="mt-2 max-h-96 overflow-auto rounded-lg border bg-muted p-3 font-mono text-xs leading-relaxed"
        >
          {log.join('\n')}
        </pre>
      ) : null}
    </li>
  )
}

export function DeploymentSteps({ steps, now }: { steps: DeployStep[]; now: number }) {
  const t = useText()
  const shown = visibleSteps(steps)
  return (
    <ol aria-label={t('Deployment steps')} className="space-y-3">
      {shown.map((step, i) => (
        <Step key={step.id} step={step} now={now} last={i === shown.length - 1} />
      ))}
    </ol>
  )
}
