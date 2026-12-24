'use client'

import dynamic from 'next/dynamic'
import { useEffect, useMemo, useRef, useState } from 'react'

import { useText } from '#text'
import { classes } from '@/lib/classes'
import type { FlowProps } from './flow'
import { EDGE, FOOT, mirrored } from './shape'
import type { Shape } from './shape'
import { Still } from './still'

const Flow = dynamic(() => import('./flow').then((file) => file.Flow), { ssr: false }) as <Data>(
  props: FlowProps<Data>
) => React.ReactNode

/** Under this width of the board itself the tall drawing is shown. The class names below say the same. */
const NARROW = 672

/**
 * A drawing of parts and the links between them. It stands still at first, as the server sent it; when
 * it comes near the screen React Flow takes its place, at the same size. A table with the same facts
 * always stands beside it.
 */
export function Board<Data>({
  wide,
  tall,
  className,
  ...rest
}: Omit<FlowProps<Data>, 'shape' | 'onReady'> & {
  wide: Shape<Data>
  /** the same for a narrow place, from top to bottom */
  tall?: Shape<Data>
  className?: string
}) {
  const { language } = useText()
  const box = useRef<HTMLDivElement>(null)
  const [narrow, setNarrow] = useState<boolean | null>(null)
  const [near, setNear] = useState(false)
  const [ready, setReady] = useState(false)
  const shapes = useMemo(() => {
    const turn = (shape: Shape<Data>) => (language === 'ar' ? mirrored(shape) : shape)
    return { wide: turn(wide), tall: tall ? turn(tall) : null }
  }, [language, wide, tall])

  useEffect(() => {
    const element = box.current
    if (!element) return
    const size = new ResizeObserver(([entry]) => setNarrow(entry.contentRect.width < NARROW))
    size.observe(element)
    let idle = 0
    const sight = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return
        sight.disconnect()
        // what can be read comes first
        if ('requestIdleCallback' in window) idle = requestIdleCallback(() => setNear(true), { timeout: 2000 })
        else setNear(true)
      },
      { rootMargin: '300px' }
    )
    sight.observe(element)
    return () => {
      size.disconnect()
      sight.disconnect()
      if (idle) cancelIdleCallback(idle)
    }
  }, [])

  const under = rest.play ? EDGE : FOOT
  const ratio = (shape: Shape<Data>) => `${shape.width + 2 * EDGE} / ${shape.height + EDGE + under}`
  return (
    <div ref={box} className="@container" style={{ '--wide': ratio(wide), '--tall': ratio(tall ?? wide) } as React.CSSProperties}>
      <div
        className={classes(
          'relative max-h-[42rem] min-h-72 w-full overflow-hidden aspect-(--tall) @2xl:aspect-(--wide)',
          className
        )}
      >
        <div
          aria-hidden={ready || undefined}
          className={classes('absolute inset-0 grid', ready && 'invisible')}
          style={{ padding: EDGE, paddingBottom: under }}
        >
          <Still
            shape={shapes.wide}
            look={rest.look}
            label={rest.label}
            className={shapes.tall ? '@max-2xl:hidden' : undefined}
          />
          {shapes.tall ? <Still shape={shapes.tall} look={rest.look} label={rest.label} className="@2xl:hidden" /> : null}
        </div>
        {near && narrow !== null ? (
          <Flow {...rest} shape={narrow && shapes.tall ? shapes.tall : shapes.wide} onReady={() => setReady(true)} />
        ) : null}
      </div>
    </div>
  )
}
