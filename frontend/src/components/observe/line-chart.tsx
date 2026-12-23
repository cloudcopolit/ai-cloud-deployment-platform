'use client'

import type { Series } from '@/lib/api/schemas'
import { TITLES, formatMoment, formatValue, nearest, pieces, top, type Point } from '@/lib/observe/chart'

const WIDTH = 1000
const HEIGHT = 100

function path(points: Point[], x: (at: number) => number, y: (value: number) => number): string {
  return points.map((p, i) => `${i ? 'L' : 'M'}${x(p.at).toFixed(1)} ${y(p.value).toFixed(2)}`).join('')
}

function Dot({ left, top: from }: { left: number; top: number }) {
  return (
    <span
      aria-hidden
      className="absolute size-2 -translate-1/2 rounded-full bg-chart-1 ring-2 ring-card"
      style={{ left: `${left}%`, top: `${from}%` }}
    />
  )
}

/**
 * One measure over time. All charts of a page share the moment somebody points at, so that a
 * peak in one can be compared with the others. The plot stretches; text is HTML around it.
 */
export function LineChart({
  series,
  of,
  from,
  to,
  stepS,
  moment,
  onMoment
}: {
  series: Series
  /** the thing it belongs to, for people who hear the page */
  of: string
  from: number
  to: number
  stepS: number
  moment: number | null
  onMoment: (at: number | null) => void
}) {
  const hours = (to - from) / 3_600_000
  const highest = top(series)
  const lines = pieces(series, stepS)
  const points = lines.flat()
  const x = (at: number) => ((at - from) / (to - from)) * WIDTH
  const y = (value: number) => HEIGHT - (value / highest) * HEIGHT
  const pointed = moment === null ? null : nearest(points, moment, stepS)
  const shown = pointed ?? (moment === null ? (points.at(-1) ?? null) : null)
  const title = TITLES[series.name]

  function step(direction: number) {
    const now = pointed ? points.indexOf(pointed) : points.length - (direction > 0 ? 1 : 0)
    const next = points[Math.min(points.length - 1, Math.max(0, now + direction))]
    if (next) onMoment(next.at)
  }

  return (
    <figure className="min-w-0 space-y-2">
      <figcaption className="flex items-baseline justify-between gap-3">
        <span className="text-sm text-muted-foreground">{title}</span>
        <span className="text-end whitespace-nowrap">
          {pointed ? <span className="mr-2 text-xs text-muted-foreground">{formatMoment(pointed.at, hours)}</span> : null}
          <span className="font-semibold tabular-nums">{shown ? formatValue(shown.value, series.unit) : '—'}</span>
        </span>
      </figcaption>
      {points.length ? (
        <div className="flex gap-2">
          <div
            role="slider"
            tabIndex={0}
            aria-label={`${title}, ${of}`}
            aria-valuemin={points[0]?.at}
            aria-valuemax={points.at(-1)?.at}
            aria-valuenow={shown?.at ?? points.at(-1)?.at}
            aria-valuetext={
              shown ? `${formatValue(shown.value, series.unit)} at ${formatMoment(shown.at, hours)}` : 'nothing measured'
            }
            className="relative h-24 min-w-0 flex-1 touch-pan-y rounded-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            onPointerMove={(event) => {
              const box = event.currentTarget.getBoundingClientRect()
              onMoment(from + ((event.clientX - box.left) / box.width) * (to - from))
            }}
            onPointerLeave={() => onMoment(null)}
            onBlur={() => onMoment(null)}
            onKeyDown={(event) => {
              const move = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -10, PageUp: 10 }[event.key]
              const edge = { Home: points[0], End: points.at(-1) }[event.key]
              if (move === undefined && !edge) return
              event.preventDefault()
              if (edge) onMoment(edge.at)
              else if (move) step(move)
            }}
          >
            <svg
              viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
              preserveAspectRatio="none"
              className="absolute inset-0 size-full overflow-visible"
              aria-hidden
            >
              {[0, 0.5, 1].map((share) => (
                <line
                  key={share}
                  x1={0}
                  x2={WIDTH}
                  y1={share * HEIGHT}
                  y2={share * HEIGHT}
                  className="stroke-border"
                  vectorEffect="non-scaling-stroke"
                />
              ))}
              {lines.map((line) => (
                <path
                  key={line[0]?.at}
                  d={path(line, x, y)}
                  fill="none"
                  className="stroke-chart-1"
                  strokeWidth={2}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  vectorEffect="non-scaling-stroke"
                />
              ))}
            </svg>
            {lines
              .filter((line) => line.length === 1)
              .flat()
              .map((lone) => (
                <Dot key={lone.at} left={x(lone.at) / 10} top={y(lone.value)} />
              ))}
            {pointed ? (
              <>
                <span
                  aria-hidden
                  className="absolute inset-y-0 w-px bg-border-strong"
                  style={{ left: `${x(pointed.at) / 10}%` }}
                />
                <Dot left={x(pointed.at) / 10} top={y(pointed.value)} />
              </>
            ) : null}
          </div>
          <div
            aria-hidden
            className="flex w-12 shrink-0 flex-col justify-between text-xs text-muted-foreground tabular-nums [&>span]:leading-none"
          >
            <span>{formatValue(highest, series.unit)}</span>
            <span>{formatValue(highest / 2, series.unit)}</span>
            <span>0</span>
          </div>
        </div>
      ) : (
        <p className="flex h-24 items-center justify-center rounded-lg border border-dashed px-3 text-center text-sm text-muted-foreground">
          Nothing measured in this time.
        </p>
      )}
      {points.length ? (
        <div aria-hidden className="mr-14 flex justify-between text-xs text-muted-foreground tabular-nums">
          <span>{formatMoment(from, hours)}</span>
          <span>{formatMoment((from + to) / 2, hours)}</span>
          <span>{formatMoment(to, hours)}</span>
        </div>
      ) : null}
    </figure>
  )
}
