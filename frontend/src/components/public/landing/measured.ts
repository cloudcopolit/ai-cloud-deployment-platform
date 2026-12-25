import type { Plain } from '@/lib/text/say'
import type { LogoName } from './logos'

/* What the landing page says about time and money was measured on a real AWS account on 24 December
   2026: smallest sizes, Ireland (project_context/batch-reports/real-aws-2.md). When it is measured
   again, this file changes and nothing else. */

export type Run = {
  id: string
  name: Plain
  about: Plain
  logos: LogoName[]
  /** what AWS charges a month */
  usd: number
  /** seconds */
  buildAndPlan: number
  create: number
  start: number
}

export const RUNS: Run[] = [
  {
    id: 'static',
    name: 'A static site in React',
    about: 'No server at all',
    logos: ['react'],
    usd: 0,
    buildAndPlan: 90,
    create: 183,
    start: 0
  },
  {
    id: 'three',
    name: 'React, FastAPI, PostgreSQL',
    about: 'Three services in one repository',
    logos: ['react', 'fastapi', 'postgresql'],
    usd: 48.28,
    buildAndPlan: 106,
    create: 798,
    start: 179
  },
  {
    id: 'eleven',
    name: 'Online Boutique, 11 services',
    about: 'Eleven services in five languages',
    logos: ['go', 'dotnet', 'redis'],
    usd: 161.26,
    buildAndPlan: 141,
    create: 804,
    start: 120
  }
]

export const PHASES = [
  { key: 'buildAndPlan', name: 'Build and plan', fill: 'var(--foreground)', dot: 'bg-foreground' },
  { key: 'create', name: 'Create on AWS', fill: 'var(--brand-blue)', dot: 'bg-brand-blue' },
  { key: 'start', name: 'Database, start and check', fill: 'var(--accent-strong)', dot: 'bg-accent-strong' }
] as const satisfies { key: keyof Run; name: Plain; fill: string; dot: string }[]

/** The run that the board at the top of the page shows, step by step. The first two are done before
 *  anybody approves. */
export const EXAMPLE = {
  repository: 'full-stack-fastapi-template',
  usd: 48.28,
  steps: [
    { name: 'Build the images', seconds: 86 },
    { name: 'Write the plan', seconds: 20 },
    { name: 'Create on AWS', seconds: 798 },
    { name: 'Prepare the database', seconds: 72 },
    { name: 'Start and check', seconds: 107 }
  ]
} as const satisfies { repository: string; usd: number; steps: { name: Plain; seconds: number }[] }

export const seconds = (run: Run) => run.buildAndPlan + run.create + run.start

export const minutes = (value: number) => `${Math.floor(value / 60)}:${String(value % 60).padStart(2, '0')}`
