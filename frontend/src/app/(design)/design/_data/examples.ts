import { z } from 'zod'

import {
  DeploymentSchema,
  DeploymentSummarySchema,
  EnvironmentSchema,
  LogLineSchema,
  SeriesSchema,
  type DeploymentSummary,
  type Environment
} from '@/lib/api/schemas'
import { AttentionSchema, DecisionFactsSchema, EnvironmentOverviewSchema } from './proposed'

/* Invented examples. Each one passes the schemas the application checks the API's answers with,
   so a page that draws them can draw the real answers. */

export const NOW = '2026-12-23T04:25:00Z'
const ago = (minutes: number) => new Date(Date.parse(NOW) - minutes * 60_000).toISOString()
const HOUR = 60
const DAY = 24 * HOUR

const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`
const EVERYTHING = ['view', 'details', 'develop', 'deploy', 'approve', 'variables', 'environments', 'connections', 'members', 'audit']

const PEOPLE = {
  mariam: { kind: 'person', name: 'Mariam Adel' },
  you: { kind: 'person', name: 'Omar Khaled', you: true },
  ci: { kind: 'token', name: 'ci-release', of: 'Mariam Adel' },
  rule: { kind: 'rule', name: 'main goes to staging' }
} as const

const SETTINGS = {
  cpu: 512, memory: 1024, min_tasks: 2, max_tasks: 6, services: {}, log_days: 30, monthly_budget_usd: 200,
  access: 'public', allowed_cidrs: [], egress_ports: [443],
  database: { instance_class: 'db.t4g.small', storage_gb: 20, max_storage_gb: 100, multi_az: true, backup_days: 14, final_snapshot: true, require_tls: false },
  cache: { node_type: 'cache.t4g.small', standby: true }
}

function environment(n: number, name: string, size: Environment['size'], change: Partial<Environment> = {}): Environment {
  return EnvironmentSchema.parse({
    id: id(n), project_id: id(100), aws_account_id: id(200), server_id: null, server_port: null, name, size,
    settings: size === 'production' ? SETTINGS : { ...SETTINGS, access: 'private', allowed_cidrs: ['203.0.113.7/32'], min_tasks: 1, max_tasks: 1 },
    protected: size === 'production', restricted: false, four_eyes: size === 'production', permissions: EVERYTHING,
    created_at: ago(90 * DAY), updated_at: ago(3 * HOUR), pending_settings: [], has_infrastructure: true,
    url: `https://${name}.example.com`, live_deployment_id: id(n + 300), latest_deployment_id: id(n + 300), latest_deployment_status: 'SUCCESS',
    ...change
  })
}

const SHOP = { id: id(100), name: 'Bookshop' }
const BILLING = { id: id(101), name: 'Invoices' }
export const production = environment(1, 'production', 'production', { url: 'https://shop.example.com', latest_deployment_status: 'AWAITING_APPROVAL', pending_settings: ['cache.node_type'] })

export const overview = z.array(EnvironmentOverviewSchema).parse([
  {
    environment: environment(4, 'live', 'production', { project_id: BILLING.id, url: 'https://billing.example.com' }), project: BILLING,
    health: { state: 'failing', since: ago(7), checked_at: ago(1), latency_ms: null },
    release: { commit_sha: 'b71e90c4d1', at: ago(3 * DAY), by: PEOPLE.mariam }, monthly_usd: 73.4, open_alerts: 1, waiting: 0
  },
  {
    environment: production, project: SHOP,
    health: { state: 'healthy', since: ago(12 * DAY), checked_at: ago(1), latency_ms: 84 },
    release: { commit_sha: '4f2a91c07e', at: ago(2 * DAY), by: PEOPLE.you }, monthly_usd: 125.24, open_alerts: 0, waiting: 1
  },
  {
    environment: environment(2, 'staging', 'staging'), project: SHOP,
    health: { state: 'healthy', since: ago(5 * DAY), checked_at: ago(1), latency_ms: 121 },
    release: { commit_sha: '8c21f4eab0', at: ago(5 * HOUR), by: PEOPLE.rule }, monthly_usd: 61.22, open_alerts: 0, waiting: 0
  },
  {
    environment: environment(3, 'mariam-dev', 'development'), project: SHOP,
    health: { state: 'unwatched', since: null, checked_at: null, latency_ms: null },
    release: { commit_sha: 'e09b13f2aa', at: ago(26 * HOUR), by: PEOPLE.mariam }, monthly_usd: 38.05, open_alerts: 0, waiting: 0
  },
  {
    environment: environment(5, 'staging', 'staging', { project_id: BILLING.id, has_infrastructure: false, url: null, live_deployment_id: null, latest_deployment_status: 'FAILED' }), project: BILLING,
    health: { state: 'nothing_runs', since: null, checked_at: null, latency_ms: null },
    release: null, monthly_usd: null, open_alerts: 0, waiting: 0
  }
])

export const attention = z.array(AttentionSchema).parse([
  {
    id: 'a1', tone: 'bad', title: 'The application does not answer', text: '7 checks in a row failed: 502 from https://billing.example.com.', since: ago(7),
    environment: { id: id(4), name: 'live', size: 'production' }, project_name: BILLING.name
  },
  {
    id: 'a2', tone: 'warn', title: 'The first release failed', text: 'The container stopped at once: DATABASE_URL has no value here.', since: ago(9 * HOUR),
    environment: { id: id(5), name: 'staging', size: 'staging' }, project_name: BILLING.name
  }
])

function summary(n: number, change: Partial<DeploymentSummary>): DeploymentSummary {
  return DeploymentSummarySchema.parse({
    id: id(n), project_id: SHOP.id, environment: { id: id(1), name: 'production', size: 'production' }, status: 'SUCCESS', terminal: true, kind: 'release',
    commit_sha: '4f2a91c07e', created_at: ago(2 * DAY), completed_at: ago(2 * DAY - 8), created_by: id(900), monthly_cost_usd: 125.24, error_code: null, error_message: null,
    ...change
  })
}

export const history: (DeploymentSummary & { by: z.infer<typeof DecisionFactsSchema>['requested_by'] })[] = [
  { ...summary(401, { status: 'AWAITING_APPROVAL', terminal: false, commit_sha: '8c21f4eab0', created_at: ago(34), completed_at: null, monthly_cost_usd: 148.6 }), by: PEOPLE.mariam },
  { ...summary(301, {}), by: PEOPLE.you },
  { ...summary(299, { status: 'CANCELLED', commit_sha: '31d07ab9f4', created_at: ago(2 * DAY + 3 * HOUR) }), by: PEOPLE.ci },
  { ...summary(290, { kind: 'rollback', commit_sha: 'c5510e88d2', created_at: ago(6 * DAY) }), by: PEOPLE.you },
  { ...summary(288, { status: 'FAILED', commit_sha: 'f3a8821bc6', created_at: ago(6 * DAY + 25), error_message: 'The application did not answer within 5 minutes.' }), by: PEOPLE.ci }
]

const step = (order: number, step_type: string, status: string, from: number | null, to: number | null, output_data: Record<string, unknown> | null = null) => ({
  id: id(500 + order), step_type, step_order: order, status, started_at: from === null ? null : ago(from), completed_at: to === null ? null : ago(to),
  error_code: null, error_message: null, output_data
})

const change = (address: string, action: string) => ({ address, type: /(?:^|\.)((?:aws|random)_\w+)\./.exec(address)?.[1] ?? '', action })
const CACHE = 'module.cache[0].aws_elasticache_replication_group.this'

export const plan = DeploymentSchema.parse({
  ...summary(401, { status: 'AWAITING_APPROVAL', terminal: false, commit_sha: '8c21f4eab0', created_at: ago(34), completed_at: null, monthly_cost_usd: 148.6 }),
  repository_id: id(700), architecture_version_id: id(701), analysis_id: id(702), permissions: EVERYTHING, details_hidden: false, trigger_type: 'MANUAL', cancel_requested: false,
  aws_account_id: id(200), server_id: null, server_name: null, promoted_from_id: id(302), rolled_back_from_id: null, rollback_target_id: null, started_at: ago(34),
  from_repository: true,
  services: [
    { name: 'web', image_uri: '111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/bookshop@sha256:9b1f7c2e4a6d8f0b1c3e5a7092b4d6f8e1a3c5b7d9f0e2a4c6b8d0f1a3c5e7b9', path: '/', command: null, release_command: 'npm run migrate', cpu: 512, memory: 1024, min_tasks: 2, max_tasks: 6 },
    { name: 'search', image_uri: '111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/bookshop-search@sha256:27d4e6f8a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7', path: '/search', command: null, release_command: null, cpu: 256, memory: 512, min_tasks: 1, max_tasks: 2 }
  ],
  site: null, region: 'eu-west-1', access: 'public', allowed_cidrs: [], domain: 'shop.example.com', monthly_budget_usd: 200,
  plan_hash: '5d1e8c40b7f2a96e3c08d7b1f4a25e9c6b30d8f7a1e2c4b59f60738d1a2b3c4d',
  plan_summary: {
    add: 6, change: 6, destroy: 1, tofu_version: '1.10.9',
    resources: [
      change('module.services[0].aws_ecs_task_definition.this["search"]', 'create'),
      change('module.services[0].aws_ecs_service.this["search"]', 'create'),
      change('module.edge.aws_cloudfront_distribution.this', 'update'),
      change('module.services[0].aws_ecs_task_definition.this["web"]', 'replace'),
      change('module.services[0].aws_ecs_service.this["web"]', 'update'),
      change('module.services[0].aws_appautoscaling_target.this["web"]', 'update'),
      change('module.services[0].aws_ecs_service.this["mailer"]', 'delete'),
      change(CACHE, 'replace'),
      change('module.edge.aws_lb_listener.this["search"]', 'create'),
      change('module.network[0].aws_vpc_security_group_ingress_rule.edge_to_tasks["search"]', 'create')
    ]
  },
  cost_estimate: {
    monthly_total: 148.6, monthly_change: 23.36, pricing_as_of: '2026-12-01',
    lines: [
      { item: 'Service web', monthly_usd: 36.04, basis: '2 copies x 0.5 vCPU, 1 GB' },
      { item: 'Service search', monthly_usd: 9.01, basis: '1 copy x 0.25 vCPU, 0.5 GB' },
      { item: 'Database', monthly_usd: 57.55, basis: 'db.t4g.small with a standby, 20 GB' },
      { item: 'Cache', monthly_usd: 28.0, basis: 'cache.t4g.small with a standby' },
      { item: 'Load balancer', monthly_usd: 18.0, basis: 'hours and 0.2 units (assumption)' }
    ]
  },
  policy_results: [
    { id: 'TYPES', passed: true, message: 'Only the resource types this stack is made of.' },
    { id: 'INGRESS', passed: true, message: 'Nothing in the network accepts connections from the internet.' },
    { id: 'KEEPS_DATA', passed: true, message: 'The database and the public address stay.' },
    { id: 'PRIVATE_DATA', passed: true, message: 'Databases and caches are encrypted and unreachable from the internet.' },
    { id: 'IAM', passed: true, message: 'IAM policies name exact actions and resources.' },
    { id: 'TAGS', passed: true, message: "Every resource carries the environment's tag." },
    { id: 'BUDGET', passed: true, message: 'About $148.60 a month; the budget is $200.00.' }
  ],
  outputs: null, health: null, destroy_check: null, sessions: [], url: null, approval: null, resources: [],
  steps: [
    step(1, 'SOURCE', 'SUCCESS', 34, 34, { files: 214 }),
    step(2, 'BUILD', 'SUCCESS', 34, 30, { built: ['search'], reused: ['web'] }),
    step(3, 'PLAN', 'SUCCESS', 30, 29, null),
    step(4, 'POLICY_CHECK', 'SUCCESS', 29, 29, null),
    step(5, 'APPROVAL', 'RUNNING', 29, null, null),
    step(6, 'APPLY', 'QUEUED', null, null),
    step(7, 'RELEASE', 'QUEUED', null, null),
    step(8, 'ROLLOUT', 'QUEUED', null, null),
    step(9, 'HEALTH_CHECK', 'QUEUED', null, null)
  ]
})

export const facts = DecisionFactsSchema.parse({
  requested_by: PEOPLE.mariam,
  decided_by: null,
  because: { [CACHE]: ['subnet_group_name'] },
  audit: [
    { id: '1', at: ago(34), action: 'Promotion requested', actor: PEOPLE.mariam, hash: null },
    { id: '2', at: ago(30), action: 'Image built for search', actor: PEOPLE.rule, hash: null },
    { id: '3', at: ago(29), action: 'Plan written', actor: PEOPLE.rule, hash: '5d1e8c40b7f2' }
  ]
})
export const YOU = PEOPLE.you

const wave = (n: number, base: number, size: number, seed: number) => {
  const swing = Math.sin((n + seed) / 5) * 0.5 + Math.sin((n + seed) / 13) * 0.35 + (((n * 37 + seed * 11) % 17) / 17 - 0.5) * 0.3
  return Math.max(0, base + swing * size)
}
const series = (name: string, of: string, unit: string, value: (n: number) => number) =>
  SeriesSchema.parse({ name, of, unit, points: Array.from({ length: 72 }, (_, n) => [ago((71 - n) * 5), Math.round(value(n) * 10) / 10]) })

export const metrics = [
  series('requests', 'site', 'per_minute', (n) => wave(n, 420, 190, 3)),
  series('errors', 'site', 'count', (n) => (n > 40 && n < 46 ? 6 - Math.abs(43 - n) * 2 : 0)),
  series('latency', 'site', 'milliseconds', (n) => wave(n, 92, 26, 8) + (n > 39 && n < 47 ? 60 : 0)),
  series('cpu', 'web', 'percent', (n) => wave(n, 41, 18, 5))
]

const line = (seconds: number, service: string, text: string) =>
  LogLineSchema.parse({ at: new Date(Date.parse(NOW) - seconds * 1000).toISOString(), service, copy_id: 'a1b2c3', text })

export const logs = [
  line(212, 'web', 'GET /books/9780141439518 200 41ms'),
  line(198, 'web', '{"level":"info","message":"order placed","order":"8831","items":3,"ms":112}'),
  line(171, 'mailer', 'sent confirmation for order 8831'),
  line(140, 'web', '{"level":"error","message":"payment provider did not answer","order":"8832","attempt":1,"timeout_ms":3000,"token":"[hidden]"}'),
  line(137, 'web', '{"level":"info","message":"payment accepted","order":"8832","attempt":2,"ms":640}'),
  line(95, 'web', 'GET /search?q=mahfouz 200 58ms'),
  line(61, 'mailer', 'Error: connection to smtp.example.com closed, trying again in 30 s'),
  line(31, 'mailer', 'sent confirmation for order 8832'),
  line(4, 'web', 'GET / 200 12ms')
]
