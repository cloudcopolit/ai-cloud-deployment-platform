'use client'

import { X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { Board } from '@/components/board/board'
import type { Shape } from '@/components/board/shape'
import type { Look } from '@/components/board/still'
import { Button } from '@/components/ui/button'
import type { PlanComponent } from '@/lib/api/schemas'
import { cn } from '@/lib/utils'
import type { PartData } from './shape'
import { Tile } from './tile'
import { useText } from '#text'

/**
 * The parts of an application on the board. A click or Enter opens one of them beside the drawing: a
 * window over it would hide what it speaks of.
 */
export function PartsBoard<Data extends PartData>({
  wide,
  tall,
  look,
  label,
  details,
  className,
  children
}: {
  wide: Shape<Data>
  tall: Shape<Data>
  look: Look<Data>
  label: string
  details: (component: PlanComponent) => React.ReactNode
  className?: string
  children?: React.ReactNode
}) {
  const t = useText()
  const [open, setOpen] = useState<string | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const part = wide.parts.find(({ id }) => id === open)?.data
  const component = part?.component ?? null

  // whoever opens a part with the keyboard is taken to what it says
  useEffect(() => {
    if (open) panel.current?.focus({ preventScroll: true })
  }, [open])
  function close() {
    const from = open
    setOpen(null)
    box.current
      ?.querySelector<HTMLElement>(`.react-flow__node[data-id="${CSS.escape(from ?? '')}"]`)
      ?.focus({ preventScroll: true })
  }

  return (
    <div ref={box} className={cn('@container relative rounded-xl border bg-background', className)}>
      <Board
        wide={wide}
        tall={tall}
        look={look}
        label={label}
        open={component ? open : null}
        onOpen={(id) => setOpen(wide.parts.find((one) => one.id === id)?.data.component ? id : null)}
        className="rounded-xl"
      />
      {part && component ? (
        <div
          ref={panel}
          tabIndex={-1}
          role="group"
          aria-label={part.name}
          onKeyDown={(event) => {
            if (event.key === 'Escape') close()
          }}
          className="space-y-3 rounded-b-xl border-t bg-popover p-4 text-sm outline-none @2xl:absolute @2xl:end-3 @2xl:top-3 @2xl:z-10 @2xl:max-h-[calc(100%-1.5rem)] @2xl:w-88 @2xl:overflow-y-auto @2xl:rounded-xl @2xl:border"
        >
          <div className="flex items-center gap-2.5">
            <Tile src={part.icon} className="size-9" />
            <p className="min-w-0 flex-1 font-semibold break-words">{part.name}</p>
            <Button variant="ghost" size="icon-sm" aria-label={t('Close')} onClick={close}>
              <X aria-hidden />
            </Button>
          </div>
          {details(component)}
        </div>
      ) : null}
      {children}
    </div>
  )
}
