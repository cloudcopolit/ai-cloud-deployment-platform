import type { LogLine } from '@/lib/api/schemas'

export const SPANS = [
  { minutes: 15, label: 'Last 15 minutes' },
  { minutes: 60, label: 'Last hour' },
  { minutes: 6 * 60, label: 'Last 6 hours' },
  { minutes: 24 * 60, label: 'Last day' },
  { minutes: 7 * 24 * 60, label: 'Last 7 days' }
] as const

const TROUBLE = /\b(error|exception|fatal|panic|critical|traceback|unhandled)\b/i

export function looksLikeTrouble(text: string): boolean {
  return TROUBLE.test(text)
}

const sameLine = (a: LogLine, b: LogLine) => a.at === b.at && a.copy_id === b.copy_id && a.text === b.text

/** Puts earlier lines before the ones on the page. Both ends name the same moment, so lines of
 * that moment can come twice. */
export function withEarlier(earlier: LogLine[], shown: LogLine[]): LogLine[] {
  const edge = shown[0]?.at
  const known = shown.filter((line) => line.at === edge)
  return [...earlier.filter((line) => !known.some((other) => sameLine(line, other))), ...shown]
}

const two = (n: number) => String(n).padStart(2, '0')

/** "14:03:07", with the day in front when it is another one. */
export function lineTime(iso: string, now: Date): string {
  const at = new Date(iso)
  const clock = `${two(at.getHours())}:${two(at.getMinutes())}:${two(at.getSeconds())}`
  if (at.toDateString() === now.toDateString()) return clock
  return `${two(at.getMonth() + 1)}-${two(at.getDate())} ${clock}`
}

export function asText(lines: LogLine[]): string {
  return lines.map((line) => `${line.at} ${line.service}/${line.copy_id} ${line.text}`).join('\n')
}
