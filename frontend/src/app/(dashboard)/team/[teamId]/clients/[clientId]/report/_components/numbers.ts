import type { Say } from '@/lib/text/say'

export const minutes = (count: number, t: Say): string => (count === 1 ? t('1 minute') : t('{count} minutes', { count }))

/** "2026-11" for the month before 2026-12-01, or its last day: "2026-11-30". */
export function monthNear(first: string, by: number, what: 'month' | 'last' = 'month'): string {
  const [year, month] = first.split('-').map(Number)
  const at = what === 'last' ? new Date(Date.UTC(year, month + by, 0)) : new Date(Date.UTC(year, month - 1 + by, 1))
  return at.toISOString().slice(0, what === 'last' ? 10 : 7)
}
