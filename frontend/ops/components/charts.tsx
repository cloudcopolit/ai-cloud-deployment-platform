'use client'

import { StackedBars } from '@/components/charts/stacked-bars'
import { formatMoney, monthName } from '@/lib/billing'
import { monthsAsBars, stackOf } from '@/lib/charts/stack'
import type { Schemas } from '~/lib/api'

const usd = (value: number) => (value > 0 && value < 0.01 ? '< $0.01' : formatMoney(value))

/** What the language models cost on each day. A day with a call that has no price says so. */
export function AiByDay({ days, rows }: { days: number; rows: Schemas['AiDay'][] }) {
  const last = rows.at(-1)?.day
  if (!last) return <p className="text-sm text-muted-foreground">No calls in this time.</p>
  // every day has a place, also one on which nothing was asked
  const all = Array.from({ length: Math.min(days, 30) }, (_, i) =>
    new Date(Date.parse(last) - (Math.min(days, 30) - 1 - i) * 86_400_000).toISOString().slice(0, 10)
  )
  const stack = stackOf(
    all.map((day) => ({ id: day, label: `${Number(day.slice(8))} ${monthName(day).slice(0, 3)}` })),
    rows.map((row) => ({ bar: row.day, id: row.provider, name: row.provider, value: row.usd ?? 0 })),
    'Others'
  )
  const unpriced = rows.filter((row) => row.usd === null).length
  return (
    <div className="space-y-2">
      <StackedBars stack={stack} label="Cost of the language models day by day" of="Day" format={usd} />
      {unpriced ? (
        <p className="text-sm text-muted-foreground">
          {unpriced} {unpriced === 1 ? 'entry has' : 'entries have'} calls without a price. They are not in the bars.
        </p>
      ) : null}
    </div>
  )
}

/** Two pictures and never two scales in one: what customers pay AWS, and what they paid us. */
export function MoneyByMonth({ months }: { months: Schemas['MoneyMonth'][] }) {
  const bars = monthsAsBars(months)
  const currencies = [...new Set(months.flatMap(({ paid }) => paid.map((row) => row.currency)))]
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <div className="space-y-2">
        <h3 className="text-sm font-medium">AWS we look after</h3>
        <StackedBars
          label="What customers paid AWS for what we look after"
          of="Month"
          format={(value) => formatMoney(value)}
          stack={stackOf(
            bars,
            months.map((month) => ({ bar: month.first, id: 'aws', name: 'AWS', value: month.aws_usd })),
            'Others'
          )}
        />
      </div>
      {currencies.map((currency) => (
        <div key={currency} className="space-y-2">
          <h3 className="text-sm font-medium">Paid to us in {currency}</h3>
          <StackedBars
            label={`What customers paid us in ${currency}`}
            of="Month"
            format={(value) => formatMoney(value, currency)}
            stack={stackOf(
              bars,
              months.flatMap((month) =>
                month.paid
                  .filter((row) => row.currency === currency)
                  .map((row) => ({ bar: month.first, id: currency, name: currency, value: row.amount }))
              ),
              'Others'
            )}
          />
        </div>
      ))}
    </div>
  )
}
