'use client'

import { createContext, useContext, useSyncExternalStore } from 'react'

import { formatRelative } from '@/lib/format'
import type { Plain, Say } from '@/lib/text/say'
import { cn } from '@/lib/utils'
import { useText } from '#text'

const Clock = createContext<{ at: number; fixed: boolean } | null>(null)

/**
 * The moment the server drew the page. The browser draws the first time with the same moment, so
 * "3 minutes ago" is right at once and nothing jumps; then its own clock goes on. `fixed` stops
 * the clock, for examples and tests.
 */
export function ClockProvider({ at, fixed = false, children }: { at: string; fixed?: boolean; children: React.ReactNode }) {
  return <Clock value={{ at: Date.parse(at), fixed }}>{children}</Clock>
}

/** That moment, for whatever counts from it. */
export const useDrawnAt = (): number | null => useContext(Clock)?.at ?? null

const TICK = 15_000
const subscribe = (tell: () => void) => {
  const id = setInterval(tell, TICK)
  return () => clearInterval(id)
}

/** `here` is false on the server and for the first drawing: nobody knows the reader's zone yet. */
function useClock(): { now: number | null; here: boolean } {
  const drawn = useContext(Clock)
  const ticking = useSyncExternalStore(
    subscribe,
    () => Math.floor(Date.now() / TICK) * TICK,
    () => null
  )
  const now = drawn?.fixed ? drawn.at : (ticking ?? drawn?.at ?? null)
  return { now, here: ticking !== null }
}

const MONTHS: Plain[] = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const two = (n: number) => String(n).padStart(2, '0')

/** Written by hand: a browser and a server do not always agree on Intl's spelling. */
function inUtc(at: Date, t: Say): string {
  return t('{day} {month} {year}, {time}', {
    day: at.getUTCDate(),
    month: t(MONTHS[at.getUTCMonth()]),
    year: at.getUTCFullYear(),
    time: `${two(at.getUTCHours())}:${two(at.getUTCMinutes())} UTC`
  })
}

/** "UTC+2" */
function zoneOf(at: Date): string {
  const minutes = -at.getTimezoneOffset()
  const hours = Math.floor(Math.abs(minutes) / 60)
  return minutes ? `UTC${minutes < 0 ? '−' : '+'}${hours}${minutes % 60 ? `:${two(Math.abs(minutes) % 60)}` : ''}` : 'UTC'
}

/** In the reader's own zone, which it names. */
function inZone(at: Date, t: Say): string {
  return t('{day} {month} {year}, {time}', {
    day: at.getDate(),
    month: t(MONTHS[at.getMonth()]),
    year: at.getFullYear(),
    time: `${two(at.getHours())}:${two(at.getMinutes())} ${zoneOf(at)}`
  })
}

const clock = (at: Date, utc: boolean) =>
  (utc ? [at.getUTCHours(), at.getUTCMinutes(), at.getUTCSeconds()] : [at.getHours(), at.getMinutes(), at.getSeconds()])
    .map(two)
    .join(':')

/** The zone the times of a list are in, for its heading. */
export function Zone({ at }: { at: string }) {
  const { here } = useClock()
  return <>{here ? zoneOf(new Date(at)) : 'UTC'}</>
}

/**
 * One way to write a moment. "relative" for lists that live, "exact" with the zone wherever a
 * decision or a proof is shown, "both" where there is room, "clock" for log lines under a heading
 * that names the zone.
 */
export function Time({
  at,
  show = 'relative',
  className
}: {
  at: string | null
  show?: 'relative' | 'exact' | 'both' | 'clock'
  className?: string
}) {
  const t = useText()
  const { now, here } = useClock()
  const moment = at ? new Date(at) : null
  if (!at || !moment || Number.isNaN(moment.getTime())) return <span className={className}>—</span>
  const exact = here ? inZone(moment, t) : inUtc(moment, t)
  const relative = now === null ? exact : formatRelative(at, new Date(now), t.language)
  return (
    <time dateTime={at} title={exact} className={cn(show !== 'both' && 'whitespace-nowrap', className)}>
      {show === 'clock' ? clock(moment, !here) : show === 'exact' ? exact : relative}
      {show === 'both' && now !== null ? <span className="text-muted-foreground"> · {exact}</span> : null}
    </time>
  )
}
