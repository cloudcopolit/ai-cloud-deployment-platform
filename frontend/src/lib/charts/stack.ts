/** Bars that stand on each other: one bar for each moment, one part for each thing. */

import { monthName } from '@/lib/billing'

/** `label` stands under the bar and has to be short on a phone; `full` is for where there is room. */
type Moment = { id: string; label: string; full?: string }
export type Bar = Moment & { parts: Record<string, number> }
export type Group = { id: string; name: string; color: string }
export type Stack = { bars: Bar[]; groups: Group[] }

type Amount = { bar: string; id: string; name: string; value: number }

const REST = 'rest'
/** As many as people can tell apart. Whatever is left is one part of its own, in grey. */
export const MOST = 4

/**
 * Puts amounts together. The largest things get a colour of their own; which one depends on their
 * names and not on their size, so nothing changes its colour because it cost more this month.
 */
export function stackOf(bars: Moment[], amounts: Amount[], rest: string): Stack {
  const whole = new Map<string, { name: string; value: number }>()
  for (const { id, name, value } of amounts) whole.set(id, { name, value: (whole.get(id)?.value ?? 0) + value })
  const largest = [...whole].toSorted((a, b) => b[1].value - a[1].value).slice(0, MOST)
  const own = largest.toSorted((a, b) => a[1].name.localeCompare(b[1].name))
  const known = new Set(own.map(([id]) => id))
  const groups: Group[] = own.map(([id, { name }], i) => ({ id, name, color: `var(--series-${i + 1})` }))
  if (whole.size > groups.length) groups.push({ id: REST, name: rest, color: 'var(--series-rest)' })
  return {
    groups,
    bars: bars.map((moment) => {
      const parts: Record<string, number> = {}
      for (const one of amounts) {
        if (one.bar !== moment.id) continue
        const part = known.has(one.id) ? one.id : REST
        parts[part] = (parts[part] ?? 0) + one.value
      }
      return { ...moment, parts }
    })
  }
}

export const sumOf = (bar: Bar) => Object.values(bar.parts).reduce((sum, value) => sum + value, 0)

/** Months of the API, oldest first. The last one is not over, and its numbers go until today. */
export const monthsAsBars = (months: { first: string }[]) =>
  months.map(({ first }, i) => ({
    id: first,
    label: monthName(first).slice(0, 3),
    full: `${monthName(first)}${i === months.length - 1 ? ', until now' : ''}`
  }))
