import type { ArchitecturePlan, Deployment, PlanComponent } from '@/lib/api/schemas'
import { plan } from './examples'

/* An invented design of a small shop, for the page that shows the parts. */

const part = (id: string, type: string, depends_on: string[], rationale: string, config = {}): PlanComponent => ({
  id,
  type,
  depends_on,
  rationale,
  config
})

export const design: ArchitecturePlan = {
  schema_version: '1.0',
  source_analysis_id: 'example',
  region: 'eu-west-1',
  workload_profile: null,
  automated: true,
  components: [
    part('vpc', 'vpc', [], 'A private network. Nothing in it accepts connections from the internet.'),
    part('cdn', 'cloudfront', [], 'HTTPS on an address of its own, and the only way in.'),
    part('balancer', 'alb', ['cdn', 'vpc'], 'Sends requests to the copies that answer.'),
    part('web', 'ecs_service', ['balancer', 'registry'], 'The pages of the shop.', { cpu: 256, memory: 512, path: '/' }),
    part('mailer', 'ecs_service', ['registry'], 'Works through the queue.', { cpu: 256, memory: 512, path: null }),
    part('db', 'rds', ['vpc'], 'Orders and customers, saved every day.', { engine: 'postgres', storage_gb: 20 }),
    part('cache', 'elasticache', ['vpc'], 'Sessions and the queue.', { engine: 'valkey' }),
    part('secrets', 'secrets_manager', [], 'Passwords are read when a container starts.'),
    part('registry', 'ecr', [], 'The images of each release.')
  ],
  assumptions: [],
  security: {
    network_isolation: 'private',
    encryption_at_rest: true,
    encryption_in_transit: true,
    secrets_strategy: 'Secrets Manager',
    public_endpoints: []
  },
  cost: {
    currency: 'USD',
    monthly_total: 58.12,
    lines: [
      { component_id: 'db', monthly_usd: 14.71, basis: 'db.t4g.micro, 20 GB', pricing_source: 'price_table' },
      { component_id: 'web', monthly_usd: 9.01, basis: '1 copy of 0.25 vCPU and 0.5 GB', pricing_source: 'price_table' }
    ],
    pricing_as_of: '2026-12-01',
    confidence: 0.9
  },
  risks: []
}

const ADDRESSES = [
  'module.network[0].aws_vpc.this',
  'module.edge.aws_cloudfront_distribution.this',
  'module.balancer[0].aws_lb.this[0]',
  'module.balancer[0].aws_lb_listener.this["web"]',
  'module.database[0].aws_db_subnet_group.this',
  'module.database[0].aws_db_instance.this',
  'module.cache[0].aws_elasticache_replication_group.this',
  'aws_secretsmanager_secret.wiring[0]',
  'module.services[0].aws_ecs_task_definition.this["web"]',
  'module.services[0].aws_ecs_service.this["web"]',
  'module.services[0].aws_ecs_task_definition.this["mailer"]',
  'module.services[0].aws_ecs_service.this["mailer"]'
]

type Output = Record<string, unknown>
const MOMENTS: [status: string, apply: [string, Output?], rollout: [string, Output?]][] = [
  ['APPLY_QUEUED', ['QUEUED'], ['QUEUED']],
  [
    'APPLYING',
    [
      'RUNNING',
      {
        done: 5,
        of: 12,
        working_on: [ADDRESSES[5], ADDRESSES[6]],
        finished: ADDRESSES.slice(0, 5),
        log_tail: [`${ADDRESSES[4]}: Creation complete after 2s`, `${ADDRESSES[5]}: Creating...`, `${ADDRESSES[6]}: Creating...`]
      }
    ],
    ['QUEUED']
  ],
  ['APPLYING', ['SUCCESS'], ['RUNNING', { ready: ['web'], starting: ['mailer'], waiting: [], trying_again: { mailer: 1 } }]],
  ['SUCCESS', ['SUCCESS'], ['SUCCESS', { running: 2 }]],
  [
    'FAILED',
    ['SUCCESS'],
    ['FAILED', { failed: 'mailer', ready: ['web'], rolled_back: false, running: 1, log_tail: ['Error: SMTP_URL is not set'] }]
  ]
]

/** The deployment of that design at one of five moments. */
export function made(moment: number): Deployment {
  const [status, apply, rollout] = MOMENTS[moment]
  const step = (step_type: string, [state, output_data]: [string, Output?], step_order: number) => ({
    ...plan.steps[0],
    id: step_type,
    step_type,
    step_order,
    status: state,
    output_data: output_data ?? null,
    error_message: null
  })
  return {
    ...plan,
    status,
    terminal: status === 'SUCCESS' || status === 'FAILED',
    plan_summary: {
      ...plan.plan_summary!,
      resources: ADDRESSES.map((address) => ({ address, type: '', action: 'create', because: [], exposed: false }))
    },
    steps: [step('APPLY', apply, 1), step('ROLLOUT', rollout, 2)]
  }
}
