import type { ComponentType } from 'react'

import { classes } from '@/lib/classes'
import { Frame } from './frame'
import { Line } from './line'
import { linkId, pathBetween, type Part, type Shape } from './shape'

export type LookProps<Data> = { part: Part<Data>; dimmed?: boolean; chosen?: boolean }
export type Look<Data> = ComponentType<LookProps<Data>>

/**
 * A drawing that stands still. The server sends it, so a page is complete before any script and
 * without one; where nothing has to be opened or moved it is all there is.
 */
export function Still<Data>({
  shape,
  look: LookOf,
  label,
  className
}: {
  shape: Shape<Data>
  look: Look<Data>
  label: string
  className?: string
}) {
  const places = new Map(shape.parts.map((part) => [part.id, part]))
  return (
    <svg
      role="img"
      aria-label={label}
      viewBox={`0 0 ${shape.width} ${shape.height}`}
      className={classes('m-auto h-full', className)}
      style={{ maxWidth: shape.width, maxHeight: shape.height, width: '100%' }}
    >
      {shape.frames.map((frame) => (
        <foreignObject key={frame.id} x={frame.x} y={frame.y} width={frame.width} height={frame.height}>
          <Frame frame={frame} />
        </foreignObject>
      ))}
      {shape.links.map((link) => {
        const [from, to] = [places.get(link.from), places.get(link.to)]
        return from && to ? (
          <Line key={linkId(link)} link={link} d={pathBetween(from, to, shape.lines)} state={shape.faint ? 'faint' : undefined} />
        ) : null
      })}
      {shape.headings?.map(({ id, text, x, y, width, height, align = 'middle' }) => (
        <text
          key={id}
          x={align === 'middle' ? x + width / 2 : x}
          y={y + height - 4}
          textAnchor={align}
          className="fill-muted-foreground text-xs"
        >
          {text}
        </text>
      ))}
      {shape.parts.map((part) => (
        // room around it, for a shadow
        <foreignObject key={part.id} x={part.x - 16} y={part.y - 16} width={part.width + 32} height={part.height + 32}>
          <div style={{ padding: 16 }}>
            <div style={{ width: part.width, height: part.height }}>
              <LookOf part={part} />
            </div>
          </div>
        </foreignObject>
      ))}
    </svg>
  )
}
