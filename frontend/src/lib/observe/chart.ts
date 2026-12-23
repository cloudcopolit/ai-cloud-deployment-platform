import type { Series } from '@/lib/api/schemas'

export const TITLES: Record<Series['name'], string> = {
  requests: 'Requests a minute',
  errors: 'Answers with an error (5xx)',
  latency: 'Time to answer, slowest 5%',
  cpu: 'Processor',
  memory: 'Memory',
  copies: 'Copies running',
  connections: 'Connections',
  storage_free: 'Free storage',
  disk_used: 'Disk used'
}
const ORDER = Object.keys(TITLES) as Series['name'][]

const THINGS: Record<string, { title: string; place: number }> = {
  site: { title: 'Visitors', place: 0 },
  database: { title: 'Database', place: 2 },
  cache: { title: 'Cache', place: 3 },
  server: { title: 'The whole server', place: 4 }
}

export type Group = { of: string; title: string; service: boolean; series: Series[] }

/** What people look at first comes first: visitors, the services, then what they stand on. */
export function groups(series: Series[]): Group[] {
  const found = new Map<string, Series[]>()
  for (const one of series) found.set(one.of, [...(found.get(one.of) ?? []), one])
  const place = (of: string) => THINGS[of]?.place ?? 1
  return [...found.entries()]
    .sort(([a], [b]) => place(a) - place(b) || a.localeCompare(b))
    .map(([of, list]) => ({
      of,
      title: THINGS[of]?.title ?? of,
      service: !(of in THINGS),
      series: list.sort((a, b) => ORDER.indexOf(a.name) - ORDER.indexOf(b.name))
    }))
}

const PLAIN = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 })
const SHORT = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 })

export function formatValue(value: number, unit: Series['unit']): string {
  if (unit === 'percent') return `${PLAIN.format(value)}%`
  if (unit === 'megabytes') return value < 1024 ? `${PLAIN.format(value)} MB` : `${PLAIN.format(value / 1024)} GB`
  if (unit === 'milliseconds') return value < 1000 ? `${Math.round(value)} ms` : `${PLAIN.format(value / 1000)} s`
  return value < 10_000 ? PLAIN.format(value) : SHORT.format(value)
}

/** The top of the axis: a round number above everything. Shares of something have 100% on top, so
 * that two charts can be compared; a share of errors would be invisible that way. */
export function top(series: Series): number {
  const most = Math.max(0, ...series.points.map(([, value]) => value))
  if (series.unit === 'percent' && series.name !== 'errors') return Math.max(100, Math.ceil(most / 50) * 50)
  if (series.unit === 'megabytes') return most > 1024 ? round(most / 1024) * 1024 : round(most)
  return round(most)
}

function round(value: number): number {
  if (value <= 0) return 1
  const size = 10 ** Math.floor(Math.log10(value))
  const step = [1, 2, 4, 5, 10].find((s) => value <= s * size) ?? 10
  return step * size
}

export type Point = { at: number; value: number }

/** Lines to draw. Where numbers are missing there is no line: a gap is information. */
export function pieces(series: Series, stepS: number): Point[][] {
  const lines: Point[][] = []
  let last = -Infinity
  for (const [iso, value] of series.points) {
    const at = Date.parse(iso)
    if (at - last > stepS * 2500) lines.push([])
    lines.at(-1)?.push({ at, value })
    last = at
  }
  return lines
}

/** The point nearest to a moment, if there is one within a few steps. */
export function nearest(points: Point[], at: number, stepS: number): Point | null {
  let best: Point | null = null
  for (const point of points) {
    if (best === null || Math.abs(point.at - at) < Math.abs(best.at - at)) best = point
  }
  return best !== null && Math.abs(best.at - at) <= stepS * 1500 ? best : null
}

export type Summary = { lowest: number; average: number; highest: number; latest: number }

export function summary(series: Series): Summary | null {
  const values = series.points.map(([, value]) => value)
  const latest = values.at(-1)
  if (latest === undefined) return null
  return {
    lowest: Math.min(...values),
    average: values.reduce((sum, value) => sum + value, 0) / values.length,
    highest: Math.max(...values),
    latest
  }
}

const CLOCK = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' })
const DAY = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

export function formatMoment(at: number, hours: number): string {
  return (hours <= 24 ? CLOCK : DAY).format(at)
}
