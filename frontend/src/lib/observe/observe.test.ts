import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiFetch } from '@/lib/api/client'
import type { LogLine, Series } from '@/lib/api/schemas'
import { formatValue, groups, nearest, pieces, summary, top } from './chart'
import { asText, lineTime, looksLikeTrouble, withEarlier } from './logs'
import { look } from './read'

vi.mock('@/lib/api/client', () => ({ apiFetch: vi.fn() }))

const line = (at: string, text: string): LogLine => ({ at, service: 'web', copy_id: 'a1', text })
const series = (values: number[], change: Partial<Series> = {}): Series => ({
  name: 'cpu',
  of: 'web',
  unit: 'percent',
  points: values.map((value, i) => [new Date(i * 60_000).toISOString(), value]),
  ...change
})

describe('look', () => {
  const answers = vi.mocked(apiFetch)
  const reading = (change: object) => ({ ok: true as const, data: { state: 'DONE', id: null, logs: null, metrics: null, message: null, ...change } })
  afterEach(() => {
    vi.useRealTimers()
    answers.mockReset()
  })

  it('waits until a server has answered', async () => {
    vi.useFakeTimers()
    answers
      .mockResolvedValueOnce(reading({ state: 'WAITING', id: 'r1' }))
      .mockResolvedValueOnce(reading({ state: 'WAITING', id: 'r1' }))
      .mockResolvedValueOnce(reading({ logs: { lines: [], more: false } }))
    const found = look('e1', 'logs', { limit: 5 }, new AbortController().signal)
    await vi.runAllTimersAsync()
    expect(await found).toMatchObject({ ok: true, data: { logs: { lines: [] } } })
    expect(answers.mock.calls.map(([path]) => path)).toEqual(['/environments/e1/logs', '/readings/r1', '/readings/r1'])
  })
  it('says why there is no answer', async () => {
    answers.mockResolvedValueOnce(reading({ state: 'FAILED', message: 'The server is off.' }))
    expect(await look('e1', 'metrics', {}, new AbortController().signal)).toMatchObject({ ok: false, message: 'The server is off.' })
  })
})

describe('log lines', () => {
  it('puts earlier lines first and none twice', () => {
    const shown = [line('2026-01-01T10:00:02Z', 'c'), line('2026-01-01T10:00:03Z', 'd')]
    const earlier = [line('2026-01-01T10:00:01Z', 'a'), line('2026-01-01T10:00:02Z', 'b'), line('2026-01-01T10:00:02Z', 'c')]
    expect(withEarlier(earlier, shown).map((l) => l.text)).toEqual(['a', 'b', 'c', 'd'])
    expect(withEarlier(earlier, [])).toHaveLength(3)
  })
  it('names the day only when it is another one', () => {
    const now = new Date(2026, 0, 2, 12)
    expect(lineTime(new Date(2026, 0, 2, 9, 5, 7).toISOString(), now)).toBe('09:05:07')
    expect(lineTime(new Date(2026, 0, 1, 9, 5, 7).toISOString(), now)).toBe('01-01 09:05:07')
  })
  it('finds trouble as a word', () => {
    expect(looksLikeTrouble('[ERROR] no database')).toBe(true)
    expect(looksLikeTrouble('GET /errors.css 200')).toBe(false)
  })
  it('copies where each line came from', () => {
    expect(asText([line('2026-01-01T10:00:02Z', 'c')])).toBe('2026-01-01T10:00:02Z web/a1 c')
  })
})

describe('charts', () => {
  it('orders what people look at first', () => {
    const made = groups([series([]), series([], { of: 'server' }), series([], { of: 'api', name: 'memory' }), series([], { of: 'api' }), series([], { of: 'site', name: 'requests' })])
    expect(made.map((g) => g.of)).toEqual(['site', 'api', 'web', 'server'])
    expect(made[1]?.series.map((s) => s.name)).toEqual(['cpu', 'memory'])
  })
  it('ends the axis on a round number', () => {
    expect(top(series([3]))).toBe(100)
    expect(top(series([130]))).toBe(150)
    expect(top(series([3], { name: 'errors' }))).toBe(4)
    expect(top(series([0], { unit: 'per_minute' }))).toBe(1)
    expect(top(series([731], { unit: 'per_minute' }))).toBe(1000)
    expect(top(series([18_000], { unit: 'megabytes' }))).toBe(20 * 1024)
  })
  it('leaves a gap where nothing was measured', () => {
    const holed = series([1, 2, 3, 4, 5])
    holed.points.splice(1, 2)
    expect(pieces(holed, 60).map((p) => p.length)).toEqual([1, 2])
    expect(nearest(pieces(holed, 60).flat(), 70_000, 60)?.value).toBe(1)
    expect(nearest(pieces(holed, 60).flat(), 10 * 60_000, 60)).toBeNull()
  })
  it('sums up and writes values', () => {
    expect(summary(series([1, 5, 3]))).toEqual({ lowest: 1, average: 3, highest: 5, latest: 3 })
    expect(summary(series([]))).toBeNull()
    expect(formatValue(12.345, 'percent')).toBe('12.3%')
    expect(formatValue(5120, 'megabytes')).toBe('5 GB')
    expect(formatValue(1250, 'milliseconds')).toBe('1.3 s')
    expect(formatValue(12_345, 'per_minute')).toBe('12.3K')
  })
})
