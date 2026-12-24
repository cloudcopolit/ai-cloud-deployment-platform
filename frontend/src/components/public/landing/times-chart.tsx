'use client'

import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { useStill } from '@/lib/use-still'
import { useText } from '#text'
import { minutes, PHASES, RUNS, type Run } from './measured'

function Tip({ active, payload }: { active?: boolean; payload?: readonly { payload: Run }[] }) {
  const t = useText()
  const run = active ? payload?.[0]?.payload : undefined
  if (!run) return null
  return (
    <div dir={t.language === 'ar' ? 'rtl' : 'ltr'} className="grid gap-1 rounded-lg border bg-popover px-3 py-2 text-sm">
      <p className="font-semibold">{t(run.name)}</p>
      {PHASES.filter(({ key }) => run[key]).map(({ key, name, fill }) => (
        <p key={key} className="flex items-center gap-2">
          <span className="size-2.5 rounded-xs" style={{ background: fill }} />
          <span className="flex-1 text-muted-foreground">{t(name)}</span>
          <bdi dir="ltr" className="tabular-nums">
            {minutes(run[key])}
          </bdi>
        </p>
      ))}
    </div>
  )
}

/** The same three runs as bars. The numbers stand beside it as text, so this is only a picture. */
export function TimesChart({ chosen, onChoose }: { chosen: number; onChoose: (index: number) => void }) {
  const t = useText()
  const still = useStill()
  return (
    <div dir="ltr" className="size-full text-sm">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart
          data={RUNS}
          layout="vertical"
          barSize={30}
          margin={{ top: 4, right: 12, bottom: 0, left: 12 }}
          accessibilityLayer={false}
          onClick={(event) => {
            const index = Number(event.activeTooltipIndex)
            if (RUNS[index]) onChoose(index)
          }}
        >
          <XAxis
            type="number"
            reversed={t.language === 'ar'}
            domain={[0, 1200]}
            ticks={[0, 300, 600, 900, 1200]}
            tickFormatter={(value: number) => String(value / 60)}
            stroke="var(--border-strong)"
            tick={{ fill: 'var(--muted-foreground)', fontSize: 13 }}
            tickLine={false}
          />
          <YAxis type="category" dataKey="id" hide />
          <Tooltip content={<Tip />} cursor={{ fill: 'color-mix(in oklab, var(--foreground) 6%, transparent)' }} />
          {PHASES.map(({ key, fill }) => (
            <Bar
              key={key}
              dataKey={key}
              stackId="run"
              fill={fill}
              stroke="var(--card)"
              strokeWidth={2}
              isAnimationActive={!still}
            >
              {RUNS.map((run, i) => (
                <Cell key={run.id} fillOpacity={i === chosen ? 1 : 0.3} className="cursor-pointer transition-[fill-opacity]" />
              ))}
            </Bar>
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
