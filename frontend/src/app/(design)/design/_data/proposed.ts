import { z } from 'zod'

import { DeploymentSchema, EnvironmentSchema } from '@/lib/api/schemas'

/**
 * What the three pages need and today's API does not answer. Everything else on them comes from
 * the schemas the application uses now. Elements that depend on this carry `data-needs-api`.
 */
export const ActorSchema = z.discriminatedUnion('kind', [
  z.object({ kind: z.literal('person'), name: z.string(), you: z.boolean().optional() }),
  z.object({ kind: z.literal('token'), name: z.string(), of: z.string() }),
  z.object({ kind: z.literal('rule'), name: z.string() })
])

const HealthSchema = z.object({
  /** unwatched: the check from outside is off, so nobody knows */
  state: z.enum(['healthy', 'failing', 'unwatched', 'nothing_runs']),
  since: z.string().nullable(),
  checked_at: z.string().nullable(),
  latency_ms: z.number().nullable()
})
export type Health = z.infer<typeof HealthSchema>

/** One row of GET /overview (new): an environment with what an operator asks first. */
export const EnvironmentOverviewSchema = z.object({
  environment: EnvironmentSchema,
  project: z.object({ id: z.string(), name: z.string() }),
  health: HealthSchema,
  release: z.object({ commit_sha: z.string(), at: z.string(), by: ActorSchema }).nullable(),
  monthly_usd: z.number().nullable(),
  open_alerts: z.number(),
  waiting: z.number()
})
export type EnvironmentOverview = z.infer<typeof EnvironmentOverviewSchema>

/** Additions to GET /deployments/{id} and its audit trail. */
export const DecisionFactsSchema = z.object({
  requested_by: ActorSchema,
  decided_by: ActorSchema.nullable(),
  /** address → names of the settings that force a replacement; never their values */
  because: z.record(z.string(), z.array(z.string())),
  audit: z.array(z.object({ id: z.string(), at: z.string(), action: z.string(), actor: ActorSchema, hash: z.string().nullable() }))
})

/** One entry of "needs attention" in GET /overview (new). */
export const AttentionSchema = z.object({
  id: z.string(),
  tone: z.enum(['bad', 'warn']),
  title: z.string(),
  text: z.string(),
  since: z.string(),
  environment: EnvironmentSchema.pick({ id: true, name: true, size: true }),
  project_name: z.string()
})

export type Deployment = z.infer<typeof DeploymentSchema>
