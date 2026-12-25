import { DeploymentSchema, DeploymentSummarySchema, LogLineSchema, type Actor, type DeploymentSummary } from '@/lib/api/schemas'

/* Invented examples. Each one passes the schemas the application checks the API's answers with,
   so a page that draws them can draw the real answers. */

export const NOW = '2026-12-23T04:25:00Z'
const ago = (minutes: number) => new Date(Date.parse(NOW) - minutes * 60_000).toISOString()
const HOUR = 60
const DAY = 24 * HOUR

const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`
const EVERYTHING = [
  'view',
  'details',
  'develop',
  'deploy',
  'approve',
  'variables',
  'environments',
  'connections',
  'members',
  'audit'
]

const somebody = { token: null, you: false }
export const PEOPLE = {
  mariam: { ...somebody, kind: 'person', name: 'Mariam Adel' },
  you: { ...somebody, kind: 'person', name: 'Omar Khaled', you: true },
  ci: { ...somebody, kind: 'token', name: 'Mariam Adel', token: 'ci-release' },
  rule: { ...somebody, kind: 'rule', name: 'Mariam Adel' },
  gone: { ...somebody, kind: 'person', name: null },
  cloudpilot: { ...somebody, kind: 'cloudpilot', name: null }
} satisfies Record<string, Actor>

const SHOP = { id: id(100), name: 'Bookshop' }

function summary(n: number, change: Partial<DeploymentSummary>): DeploymentSummary {
  return DeploymentSummarySchema.parse({
    id: id(n),
    project_id: SHOP.id,
    environment: { id: id(1), name: 'production', size: 'production' },
    status: 'SUCCESS',
    terminal: true,
    kind: 'release',
    commit_sha: '4f2a91c07e',
    created_at: ago(2 * DAY),
    completed_at: ago(2 * DAY - 8),
    requested_by: PEOPLE.mariam,
    monthly_cost_usd: 125.24,
    error_code: null,
    error_message: null,
    ...change
  })
}

const step = (
  order: number,
  step_type: string,
  status: string,
  from: number | null,
  to: number | null,
  output_data: Record<string, unknown> | null = null
) => ({
  id: id(500 + order),
  step_type,
  step_order: order,
  status,
  started_at: from === null ? null : ago(from),
  completed_at: to === null ? null : ago(to),
  error_code: null,
  error_message: null,
  output_data
})

const change = (address: string, action: string) => ({
  address,
  type: /(?:^|\.)((?:aws|random)_\w+)\./.exec(address)?.[1] ?? '',
  action
})
const CACHE = 'module.cache[0].aws_elasticache_replication_group.this'

export const plan = DeploymentSchema.parse({
  ...summary(401, {
    status: 'AWAITING_APPROVAL',
    terminal: false,
    commit_sha: '8c21f4eab0',
    created_at: ago(34),
    completed_at: null,
    monthly_cost_usd: 148.6
  }),
  repository_id: id(700),
  architecture_version_id: id(701),
  architecture_id: '00000000-0000-4000-8000-0000000000a1',
  architecture_version: 1,
  analysis_id: id(702),
  permissions: EVERYTHING,
  details_hidden: false,
  trigger_type: 'MANUAL',
  cancel_requested: false,
  aws_account_id: id(200),
  server_id: null,
  server_name: null,
  promoted_from_id: id(302),
  rolled_back_from_id: null,
  rollback_target_id: null,
  your_decision: 'allowed',
  started_at: ago(34),
  from_repository: true,
  services: [
    {
      name: 'web',
      image_uri:
        '111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/bookshop@sha256:9b1f7c2e4a6d8f0b1c3e5a7092b4d6f8e1a3c5b7d9f0e2a4c6b8d0f1a3c5e7b9',
      path: '/',
      command: null,
      release_command: 'npm run migrate',
      cpu: 512,
      memory: 1024,
      min_tasks: 2,
      max_tasks: 6
    },
    {
      name: 'search',
      image_uri:
        '111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/bookshop-search@sha256:27d4e6f8a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7',
      path: '/search',
      command: null,
      release_command: null,
      cpu: 256,
      memory: 512,
      min_tasks: 1,
      max_tasks: 2
    }
  ],
  site: null,
  region: 'eu-west-1',
  access: 'public',
  allowed_cidrs: [],
  domain: 'shop.example.com',
  monthly_budget_usd: 200,
  plan_hash: '5d1e8c40b7f2a96e3c08d7b1f4a25e9c6b30d8f7a1e2c4b59f60738d1a2b3c4d',
  plan_summary: {
    add: 4,
    change: 3,
    replace: 2,
    destroy: 1,
    tofu_version: '1.10.9',
    resources: [
      change('module.services[0].aws_ecs_task_definition.this["search"]', 'create'),
      change('module.services[0].aws_ecs_service.this["search"]', 'create'),
      change('module.edge.aws_cloudfront_distribution.this', 'update'),
      change('module.services[0].aws_ecs_task_definition.this["web"]', 'replace'),
      change('module.services[0].aws_ecs_service.this["web"]', 'update'),
      change('module.services[0].aws_appautoscaling_target.this["web"]', 'update'),
      change('module.services[0].aws_ecs_service.this["mailer"]', 'delete'),
      { ...change(CACHE, 'replace'), because: ['subnet_group_name'] },
      change('module.edge.aws_lb_listener.this["search"]', 'create'),
      change('module.network[0].aws_vpc_security_group_ingress_rule.edge_to_tasks["search"]', 'create')
    ]
  },
  cost_estimate: {
    monthly_total: 148.6,
    monthly_change: 23.36,
    pricing_as_of: '2026-12-01',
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
  outputs: null,
  health: null,
  destroy_check: null,
  sessions: [],
  url: null,
  approval: null,
  resources: [],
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

const line = (seconds: number, service: string, text: string) =>
  LogLineSchema.parse({ at: new Date(Date.parse(NOW) - seconds * 1000).toISOString(), service, copy_id: 'a1b2c3', text })

export const logs = [
  line(212, 'web', 'GET /books/9780141439518 200 41ms'),
  line(198, 'web', '{"level":"info","message":"order placed","order":"8831","items":3,"ms":112}'),
  line(171, 'mailer', 'sent confirmation for order 8831'),
  line(
    140,
    'web',
    '{"level":"error","message":"payment provider did not answer","order":"8832","attempt":1,"timeout_ms":3000,"token":"[hidden]"}'
  ),
  line(137, 'web', '{"level":"info","message":"payment accepted","order":"8832","attempt":2,"ms":640}'),
  line(95, 'web', 'GET /search?q=mahfouz 200 58ms'),
  line(61, 'mailer', 'Error: connection to smtp.example.com closed, trying again in 30 s'),
  line(31, 'mailer', 'sent confirmation for order 8832'),
  line(4, 'web', 'GET / 200 12ms')
]
