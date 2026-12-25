import Link from '@/components/app/link'
import { Check } from 'lucide-react'

import { cn } from '@/lib/utils'

export type Step = {
  label: string
  state: 'done' | 'current' | 'todo'
  href?: string
}

/** The way of one commit: code, analysis, design, deployment. Each step is a page of its own. */
export function Stepper({ steps }: { steps: Step[] }) {
  return (
    <nav aria-label="Progress">
      <ol className="flex flex-wrap items-center gap-x-1 gap-y-1 text-sm">
        {steps.map((step, i) => {
          const content = (
            <>
              <span
                aria-hidden
                className={cn(
                  'grid size-5 shrink-0 place-items-center rounded-full border text-xs font-semibold',
                  step.state === 'current' ? 'border-foreground bg-foreground text-background' : 'border-border-strong'
                )}
              >
                {step.state === 'done' ? <Check className="size-3" /> : i + 1}
              </span>
              {step.label}
              {step.state === 'done' ? <span className="sr-only">, done</span> : null}
            </>
          )
          const look = cn(
            'inline-flex min-h-8 items-center gap-2 pe-1',
            step.state === 'current' ? 'font-semibold' : 'text-muted-foreground'
          )
          return (
            <li key={step.label} aria-current={step.state === 'current' ? 'step' : undefined} className="flex items-center gap-1">
              {step.href && step.state !== 'current' ? (
                <Link href={step.href} className={cn(look, 'underline-offset-4 hover:text-foreground hover:underline')}>
                  {content}
                </Link>
              ) : (
                <span className={look}>{content}</span>
              )}
              {i < steps.length - 1 ? <span aria-hidden className="mx-1 h-px w-6 bg-border-strong max-sm:w-3" /> : null}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
