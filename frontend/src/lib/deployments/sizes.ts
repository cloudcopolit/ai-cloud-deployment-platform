import type { ServiceSize } from '@/lib/api/schemas'
import { ENGLISH, type Say } from '@/lib/text/say'

/* What AWS offers. The API checks the same combinations again before anything is saved. */

const range = (from: number, to: number) => Array.from({ length: (to - from) / 1024 + 1 }, (_, i) => from + i * 1024)

/** Fargate accepts only these pairs: CPU units → memory in MiB. */
export const FARGATE: Record<number, number[]> = {
  256: [512, 1024, 2048],
  512: range(1024, 4096),
  1024: range(2048, 8192),
  2048: range(4096, 16384)
}

export const DATABASE_CLASSES: { id: string; label: string }[] = [
  { id: 'db.t4g.micro', label: '2 vCPU, 1 GB (micro)' },
  { id: 'db.t4g.small', label: '2 vCPU, 2 GB (small)' },
  { id: 'db.t4g.medium', label: '2 vCPU, 4 GB (medium)' },
  { id: 'db.t4g.large', label: '2 vCPU, 8 GB (large)' },
  { id: 'db.m7g.large', label: '2 vCPU, 8 GB, steady load (m7g.large)' }
]

export const CACHE_NODES: { id: string; label: string }[] = [
  { id: 'cache.t4g.micro', label: '0.5 GB (micro)' },
  { id: 'cache.t4g.small', label: '1.4 GB (small)' },
  { id: 'cache.t4g.medium', label: '3.1 GB (medium)' },
  { id: 'cache.m7g.large', label: '6.4 GB, steady load (m7g.large)' }
]

export const LOG_DAYS = [1, 3, 5, 7, 14, 30, 60, 90, 180, 365]

/** The closest memory that goes with a CPU size. */
export function memoryFor(cpu: number, wanted: number): number {
  const options = FARGATE[cpu] ?? [wanted]
  return options.includes(wanted) ? wanted : (options.find((m) => m >= wanted) ?? options[options.length - 1])
}

/** "0.25 vCPU, 0.5 GB, 1 to 3 copies" */
export function sizeText(size: ServiceSize, t: Say = ENGLISH): string {
  const { min_tasks: least, max_tasks: most } = size
  const copies =
    least !== most
      ? t('{least} to {most} copies', { least, most })
      : least === 1
        ? t('1 copy')
        : t('{count} copies', { count: least })
  return t.list([`${size.cpu / 1024} vCPU`, `${size.memory / 1024} GB`, copies])
}

/** The change to send: an own size that was given up has to be named, or the API keeps it. */
export function serviceChanges(
  saved: Record<string, ServiceSize>,
  wanted: Record<string, ServiceSize>
): Record<string, ServiceSize | null> {
  const givenUp = Object.keys(saved).filter((name) => !(name in wanted))
  return { ...wanted, ...Object.fromEntries(givenUp.map((name) => [name, null])) }
}
