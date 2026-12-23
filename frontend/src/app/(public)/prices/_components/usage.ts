/** What somebody would run. The page (server) and the calculator (browser) ask the API the same way. */
export type Usage = { projects: number; environments: number; aws_usd: number; servers: number }

export const START: Usage = { projects: 1, environments: 2, aws_usd: 100, servers: 0 }

export const LIMITS: Record<keyof Usage, { min: number; max: number }> = {
  projects: { min: 1, max: 200 },
  environments: { min: 1, max: 20 },
  aws_usd: { min: 0, max: 1_000_000 },
  servers: { min: 0, max: 200 }
}

/** Nothing while a field is empty or holds what the API would refuse. */
export function isWhole(usage: Usage): boolean {
  return (Object.keys(LIMITS) as (keyof Usage)[]).every(
    (key) =>
      Number.isFinite(usage[key]) &&
      usage[key] >= LIMITS[key].min &&
      usage[key] <= LIMITS[key].max &&
      (key === 'aws_usd' || Number.isInteger(usage[key]))
  )
}

export function queryOf(usage: Usage): string {
  return new URLSearchParams(Object.entries(usage).map(([key, value]) => [key, String(value)])).toString()
}
