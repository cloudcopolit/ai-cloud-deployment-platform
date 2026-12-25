import { cn } from '@/lib/utils'
import { useText } from '#text'

export type StepState = 'done' | 'running' | 'failed' | 'waiting'

const FILL: Record<StepState, string> = {
  done: 'bg-foreground/70',
  running: 'bg-info motion-safe:animate-pulse',
  failed: 'bg-destructive',
  waiting: 'bg-border'
}

/** Progress as it is known: which steps are done. Never a percentage somebody made up. */
export function StepProgress({ steps, label }: { steps: StepState[]; label: string }) {
  const t = useText()
  const done = steps.filter((step) => step === 'done').length
  return (
    <div className="flex items-center gap-3">
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={steps.length}
        aria-valuenow={done}
        aria-valuetext={t('{done} of {all} steps finished', { done, all: steps.length })}
        className="flex flex-1 gap-0.5"
      >
        {steps.map((step, i) => (
          <span key={i} className={cn('h-1.5 flex-1 rounded-[1px]', FILL[step])} />
        ))}
      </div>
      <span className="text-xs whitespace-nowrap text-muted-foreground tabular-nums">
        {t('{done} of {all} steps', { done, all: steps.length })}
      </span>
    </div>
  )
}
