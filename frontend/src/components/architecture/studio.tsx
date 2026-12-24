'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, RotateCcw } from 'lucide-react'

import { AgentPortrait } from '@/components/agents/agent-avatar'
import { SpriteIcon } from '@/components/brand/icons'
import { Button } from '@/components/ui/button'
import { AGENTS } from '@/lib/agents'
import type { ArchitecturePlan } from '@/lib/api/schemas'
import { cn } from '@/lib/utils'
import { buildSteps, revealAfter, STEP_DELAY, type BuildContext, type BuildStep } from './build'
import { hasManyContainers } from './catalog'
import { PartDetails } from './part-details'
import { PartLook } from './part-look'
import { PartsBoard } from './parts-board'
import { shapesOf } from './shape'
import { useText } from '#text'

const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

function StepGlyph({ step }: { step: BuildStep }) {
  const box = 'grid size-6 shrink-0 place-items-center rounded-md border bg-background'
  if (step.kind === 'node') {
    return (
      <span className={cn(box, 'bg-icon-surface')}>
        {step.iconSrc ? (
          // official AWS icon, unmodified
          // eslint-disable-next-line @next/next/no-img-element
          <img src={step.iconSrc} alt="" className="size-4" />
        ) : (
          <SpriteIcon name="ui-box" className="size-3.5 text-muted-foreground" />
        )}
      </span>
    )
  }
  const icon = {
    read: 'ui-file-code',
    frame: 'ui-layers',
    link: 'ui-link',
    cost: 'ui-dollar',
    review: 'ui-alert-triangle',
    gate: 'ui-shield-check'
  }[step.kind] as `ui-${string}`
  return (
    <span className={cn(box, step.kind === 'gate' ? 'text-success' : 'text-muted-foreground')}>
      <SpriteIcon name={icon} className="size-3.5" />
    </span>
  )
}

function Legend({ className, dashed, children }: { className: string; dashed?: boolean; children: React.ReactNode }) {
  return (
    <span className="flex items-center gap-1.5">
      <svg aria-hidden width="28" height="6">
        <path d="M0 3h28" className={className} strokeWidth="2" strokeDasharray={dashed ? '5 5' : undefined} />
      </svg>
      {children}
    </span>
  )
}

/**
 * The Architect's board: the diagram builds up step by step (components placed, links drawn)
 * while a reasoning panel narrates each decision the plan records. It replays the stored plan;
 * it does not invent reasoning the agent did not record.
 */
export function ArchitectureStudio({
  plan,
  context,
  autoplay
}: {
  plan: ArchitecturePlan
  context: BuildContext
  autoplay: boolean
}) {
  const steps = useMemo(() => buildSteps(plan, context), [plan, context])
  const many = hasManyContainers(plan.components)
  // sixty parts one after the other is a film nobody waits for
  const [count, setCount] = useState(() => (autoplay && !many ? 0 : steps.length))
  const [open, setOpen] = useState(autoplay && !many)
  const listRef = useRef<HTMLOListElement>(null)
  const building = count < steps.length

  useEffect(() => {
    if (!building) return
    // with reduced motion the finished board appears at once
    const id = reducedMotion()
      ? setTimeout(() => setCount(steps.length), 0)
      : setTimeout(() => setCount((n) => n + 1), count === 0 ? 400 : STEP_DELAY[steps[count - 1].kind])
    return () => clearTimeout(id)
  }, [building, count, steps])

  // keep the newest thought in view, like a streaming transcript
  useEffect(() => {
    const list = listRef.current
    if (list && building) list.scrollTo({ top: list.scrollHeight, behavior: 'smooth' })
  }, [count, building])

  const t = useText()
  const shapes = useMemo(() => shapesOf(plan, t, building ? revealAfter(steps, count) : null), [plan, t, steps, count, building])
  const shown = steps.slice(0, count)
  const current = shown.at(-1)

  function replay() {
    setOpen(true)
    setCount(0)
  }

  return (
    <div className={cn('grid grid-cols-[minmax(0,1fr)] gap-4', open && 'wide:grid-cols-[minmax(0,1fr)_22rem]')}>
      <figure className="space-y-3">
        <PartsBoard
          {...shapes}
          look={PartLook}
          label="Drawing of this design, from the visitors to the data. The table below says the same."
          details={(component) => <PartDetails component={component} plan={plan} />}
        >
          {building ? (
            <p className="absolute start-3 bottom-3 flex items-center gap-2 rounded-lg border bg-popover py-1 ps-1 pe-3 text-xs">
              <AgentPortrait agent={AGENTS.ARCHITECTURE} size="sm" working />
              The Architect is drawing…
            </p>
          ) : null}
        </PartsBoard>
        <figcaption className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-muted-foreground">
          <Legend className="stroke-info">A request goes this way</Legend>
          {many ? null : (
            <Legend className="stroke-border-strong" dashed>
              Has to be there first
            </Legend>
          )}
          <span>Open a part to read why it is there. Official AWS Architecture Icons.</span>
        </figcaption>
      </figure>

      <aside
        aria-label="How the Architect agent made it"
        className="flex h-fit max-h-[44rem] flex-col overflow-hidden rounded-xl border bg-card"
      >
        <div className="flex items-center gap-3 border-b p-3">
          <AgentPortrait agent={AGENTS.ARCHITECTURE} size="sm" working={building} />
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
            className="flex min-h-8 min-w-0 flex-1 items-center gap-1.5 text-start text-sm font-medium"
          >
            <span className="truncate">{building ? 'Thinking…' : `How it was made, in ${steps.length} steps`}</span>
            <ChevronDown
              className={cn('size-4 shrink-0 text-muted-foreground transition-transform', !open && '-rotate-90')}
              aria-hidden
            />
          </button>
          <Button type="button" variant="ghost" size="sm" onClick={replay} disabled={building}>
            <RotateCcw className="size-3.5" aria-hidden />
            Replay
          </Button>
        </div>

        {/* one polite announcement per step for screen readers */}
        <p className="sr-only" role="status" aria-live="polite">
          {building && current ? current.text : ''}
        </p>

        {open ? (
          <ol ref={listRef} tabIndex={0} aria-label="Reasoning steps" className="flex-1 space-y-3 overflow-y-auto p-3">
            {(building ? shown : steps).map((step, i, all) => {
              const live = building && i === all.length - 1
              return (
                <li key={i} className="flex gap-2.5 animate-in fade-in-0 slide-in-from-bottom-1 duration-300">
                  <StepGlyph step={step} />
                  <div className="min-w-0 space-y-0.5">
                    <p className={cn('text-sm leading-snug', live && 'font-medium')}>{step.text}</p>
                    {step.detail ? (
                      <p className="line-clamp-3 text-xs leading-relaxed text-muted-foreground">{step.detail}</p>
                    ) : null}
                  </div>
                </li>
              )
            })}
            {building && count === 0 ? <li className="text-sm font-medium">Opening the analysis report…</li> : null}
          </ol>
        ) : null}

        <p className="border-t px-3 py-2 text-xs text-muted-foreground">
          A replay of what the design records. Fixed rules made it, so the same code always gets the same design.
        </p>
      </aside>
    </div>
  )
}
