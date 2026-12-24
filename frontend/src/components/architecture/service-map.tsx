'use client'

import { useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react'

import { ComponentNode, Frame, NodeTile } from './diagram'
import type { ArchitecturePlan } from '@/lib/api/schemas'
import { AWS_ICONS } from '@/lib/aws-icons/manifest'
import { cn } from '@/lib/utils'
import { linkKey } from './build'
import { describe, type Edge } from './catalog'
import { columnsOf, linksOf } from './service-map-layout'

type Line = Edge & { d: string }

/** From the right side of a box to the left side of the next; around the outside in one column. */
function path(a: DOMRect, b: DOMRect, origin: DOMRect): string {
  const [ay, by] = [a.top + a.height / 2 - origin.top, b.top + b.height / 2 - origin.top]
  const x1 = a.right - origin.left
  if (Math.abs(a.left - b.left) < 8) return `M ${x1} ${ay} C ${x1 + 36} ${ay}, ${x1 + 36} ${by}, ${x1} ${by}`
  const [from, to] = a.left < b.left ? [x1, b.left - origin.left] : [a.left - origin.left, b.right - origin.left]
  const middle = (from + to) / 2
  return `M ${from} ${ay} C ${middle} ${ay}, ${middle} ${by}, ${to} ${by}`
}

/**
 * An application of many containers: from the visitors on the left to the data on the right. A
 * hundred links at once say nothing, so the links of one container appear when somebody points at
 * it; the table on the page has them all.
 */
export function ServiceMap({ plan }: { plan: ArchitecturePlan }) {
  const canvas = useRef<HTMLDivElement>(null)
  const [active, setActive] = useState<string | null>(null)
  const [lines, setLines] = useState<Line[]>([])
  const columns = useMemo(() => columnsOf(plan.components), [plan.components])
  const links = useMemo(() => linksOf(plan.components), [plan.components])
  const placed = new Set(columns.flatMap((c) => c.items.map((i) => i.id)))
  const around = plan.components.filter((c) => !placed.has(c.id) && c.type !== 'vpc')
  const near = new Set(links.filter((l) => l.from === active || l.to === active).flatMap((l) => [l.from, l.to]))

  const measure = useCallback(() => {
    const root = canvas.current
    if (!root) return
    const origin = root.getBoundingClientRect()
    const box = (id: string) => root.querySelector(`[data-node="${CSS.escape(id)}"]`)?.getBoundingClientRect()
    setLines(
      links.flatMap((link) => {
        const [a, b] = [box(link.from), box(link.to)]
        return a && b ? [{ ...link, d: path(a, b, origin) }] : []
      })
    )
  }, [links])

  useLayoutEffect(() => {
    measure()
    const root = canvas.current
    if (!root) return
    const observer = new ResizeObserver(measure)
    observer.observe(root)
    return () => observer.disconnect()
  }, [measure])

  return (
    <figure aria-label="Architecture diagram" className="space-y-3">
      <div className="overflow-x-auto rounded-xl border bg-muted/30">
        <div ref={canvas} className="relative mx-auto flex w-max items-stretch gap-6 p-6">
          <svg aria-hidden className="pointer-events-none absolute inset-0 size-full overflow-visible">
            {lines.map((line) => {
              const lit = line.from === active || line.to === active
              return (
                <path
                  key={linkKey(line)}
                  d={line.d}
                  fill="none"
                  strokeWidth={lit ? 2 : 1}
                  className={cn(
                    'transition-opacity',
                    lit ? 'stroke-primary' : 'stroke-border-strong',
                    !lit && (active ? 'opacity-0' : 'opacity-25')
                  )}
                />
              )
            })}
          </svg>
          <div className="flex flex-col items-center justify-center gap-1.5">
            <NodeTile src={AWS_ICONS.users.src} />
            <span className="text-xs font-medium">Visitors</span>
          </div>
          <Frame
            icon={AWS_ICONS.group_vpc.src}
            title="Private network"
            subtitle={plan.region}
            className="flex gap-10 border-[#8c4fff]/60"
          >
            {columns.map((column) => (
              <div key={column.title} className="flex flex-col gap-2">
                <p className="text-xs font-medium text-muted-foreground">
                  {column.title} <span className="font-mono">{column.items.length}</span>
                </p>
                <div className="flex flex-1 flex-col justify-center gap-2">
                  {column.items.map((component) => (
                    <div
                      key={component.id}
                      className={cn(
                        'transition-opacity',
                        active && !near.has(component.id) && active !== component.id && 'opacity-40'
                      )}
                    >
                      <ComponentNode component={component} plan={plan} active={null} onActive={setActive} small />
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </Frame>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">
        Point at a container to see whom it speaks to. Around them: {around.map((c) => describe(c).label).join(', ')}.
      </p>
    </figure>
  )
}
