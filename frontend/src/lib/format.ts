import type { Language } from '@/lib/text/language'
import { ENGLISH, type Say } from '@/lib/text/say'

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ['year', 365 * 24 * 3600],
  ['month', 30 * 24 * 3600],
  ['day', 24 * 3600],
  ['hour', 3600],
  ['minute', 60],
  ['second', 1]
]

const AGO: Record<Language, Intl.RelativeTimeFormat> = {
  en: new Intl.RelativeTimeFormat('en', { numeric: 'auto' }),
  // digits as in prices and code
  ar: new Intl.RelativeTimeFormat('ar-u-nu-latn', { numeric: 'auto' })
}

/** "3 minutes ago" / "in 2 hours". Invalid input renders as an em dash, never as a guess. */
export function formatRelative(iso: string, now: Date = new Date(), language: Language = 'en'): string {
  const then = new Date(iso)
  if (Number.isNaN(then.getTime())) return '—'
  const ahead = Math.round((then.getTime() - now.getTime()) / 1000)
  // what just happened is never "in 5 seconds": the clock of this computer is a little slow
  const seconds = ahead > 0 && ahead < 60 ? 0 : ahead
  for (const [unit, size] of UNITS) {
    if (Math.abs(seconds) >= size || unit === 'second') {
      return AGO[language].format(Math.round(seconds / size), unit)
    }
  }
  return '—'
}

export function shortSha(sha: string): string {
  return sha.slice(0, 7)
}

/** First line of a commit message, bounded. Rendered as text, never as HTML. */
export function commitTitle(message: string, max = 90): string {
  const first = message.split('\n', 1)[0] ?? ''
  return first.length > max ? `${first.slice(0, max - 1)}…` : first
}

export function formatDuration(ms: number | null | undefined, t: Say = ENGLISH): string {
  if (ms === null || ms === undefined || ms < 0) return '—'
  if (ms < 1000) return t('{ms} ms', { ms })
  const s = ms / 1000
  if (s < 60) return t('{s} s', { s: s.toFixed(1) })
  const m = Math.floor(s / 60)
  return t('{m} min {s} s', { m, s: Math.round(s % 60) })
}

const USD = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2 })

/** $18.50 — always two decimals, so small line items are not rounded away. */
export function formatUsd(amount: number): string {
  return USD.format(amount)
}

/** 768 -> "768 MB", 1536 -> "1.5 GB" */
export function formatMemory(mb: number): string {
  return mb < 1024 ? `${mb} MB` : `${Number((mb / 1024).toFixed(1))} GB`
}
