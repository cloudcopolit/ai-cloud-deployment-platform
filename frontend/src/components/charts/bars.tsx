'use client'

import { Bar, BarChart, CartesianGrid, Rectangle, ResponsiveContainer, Tooltip, XAxis, YAxis, type BarShapeProps } from 'recharts'

import { sumOf, type Bar as OneBar, type Stack } from '@/lib/charts/stack'
import { useStill } from '@/lib/use-still'

type Format = (value: number) => string

function Tip({ bar, groups, format }: { bar: OneBar | undefined; groups: Stack['groups']; format: Format }) {
  if (!bar) return null
  const parts = groups.filter(({ id }) => bar.parts[id])
  return (
    <div className="grid min-w-40 gap-1 rounded-lg border bg-popover px-3 py-2 text-xs">
      <p className="flex justify-between gap-4 font-medium">
        {bar.full ?? bar.label} <span className="tabular-nums">{format(sumOf(bar))}</span>
      </p>
      {parts.length > 1
        ? parts.map(({ id, name, color }) => (
            <p key={id} className="flex items-center gap-2 text-muted-foreground">
              <span className="size-2 rounded-xs" style={{ background: color }} />
              <span className="flex-1 truncate">{name}</span>
              <span className="text-foreground tabular-nums">{format(bar.parts[id])}</span>
            </p>
          ))
        : null}
    </div>
  )
}

/** The picture of a stack (ADR-107). Fetched by `StackedBars` when it comes near the screen. */
export function Bars({ stack, format }: { stack: Stack; format: Format }) {
  const still = useStill()
  const { bars, groups } = stack
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={bars} margin={{ top: 8, right: 4, bottom: 0, left: 4 }} maxBarSize={48} accessibilityLayer={false}>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis
          dataKey="label"
          tickLine={false}
          axisLine={{ stroke: 'var(--border-strong)' }}
          tick={{ fill: 'var(--muted-foreground)', fontSize: 12 }}
          minTickGap={12}
        />
        <YAxis
          width="auto"
          tickCount={4}
          tickLine={false}
          axisLine={false}
          tick={{ fill: 'var(--muted-foreground)', fontSize: 12 }}
          tickFormatter={(value: number) => format(value).replace(/\.00$/, '')}
        />
        <Tooltip
          cursor={{ fill: 'color-mix(in oklab, var(--foreground) 6%, transparent)' }}
          isAnimationActive={false}
          content={({ active, payload }) => (
            <Tip bar={active ? (payload?.[0]?.payload as OneBar | undefined) : undefined} groups={groups} format={format} />
          )}
        />
        {groups.map(({ id, name, color }, i) => (
          <Bar
            key={id}
            name={name}
            stackId="all"
            dataKey={(bar: OneBar) => bar.parts[id] ?? 0}
            fill={color}
            stroke="var(--card)"
            strokeWidth={2}
            isAnimationActive={!still}
            animationDuration={200}
            shape={(props: BarShapeProps) => {
              const bar = bars[props.index]
              const top = groups.slice(i + 1).every((other) => !bar?.parts[other.id])
              return <Rectangle {...props} radius={top ? [4, 4, 0, 0] : 0} />
            }}
          />
        ))}
      </BarChart>
    </ResponsiveContainer>
  )
}
